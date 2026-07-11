"""MIR lowering for modules, functions, methods, and nested functions."""

from __future__ import annotations

from dataclasses import dataclass

from cyc.exceptions import BUILTIN_EXCEPTIONS, exception_class_matches
from cyc.grounding.grounding_space import grounding_for_module
from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_interface,
    decorators_mark_overload,
    decorators_mark_staticmethod,
)
from cyc.hir.class_layout import class_linearization, direct_nominal_base_names, is_interface_only_class
from cyc.hir.class_layout import ordered_class_field_names
from cyc.hir.nodes import (
    HirAssign,
    HirArrayConsExpr,
    HirArrayType,
    HirAttr,
    HirBinOp,
    HirBreak,
    HirClass,
    HirConstType,
    HirConstrainedProtocolType,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirContinue,
    HirDel,
    HirExpression,
    HirFor,
    HirFuncType,
    HirFunction,
    HirGenericClassTypeObjectExpr,
    HirIf,
    HirLiteral,
    HirMatch,
    HirModule,
    HirNameRef,
    HirNewExpr,
    HirParam,
    HirProtocol,
    HirPrimitiveType,
    PrimitiveKind,
    HirRaise,
    HirRefExpr,
    HirReturn,
    HirListLiteral,
    HirListType,
    HirCrefType,
    HirDictLiteral,
    HirDictType,
    HirSetLiteral,
    HirSetType,
    HirSlice,
    HirStatement,
    HirSubscript,
    HirType,
    HirTypeObjectType,
    HirRefType,
    HirTry,
    HirTupleLiteral,
    HirTupleType,
    HirTypeAlias,
    HirUnionType,
    HirUnresolvedType,
    HirUrefType,
    HirVariantConsExpr,
    HirVariantType,
    HirVarDecl,
    HirVrefExpr,
    HirVrefType,
    HirWhile,
)
from cyc.hir.protocol_defaults import protocol_default_function
from cyc.hir.traversal import direct_hir_children
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.eh import (
    DEFAULT_EH_PERSONALITY,
    MirCatchClause,
    MirEHRegion,
    MirEndCatchInstr,
    MirLandingPad,
    MirRethrowTerminator,
    build_catch_landing_sequence,
)
from cyc.mir.exception_abi import (
    ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS,
    ExceptionLoweringMode,
)
from cyc.mir.exception_context import ExceptionAbiContextMixin
from cyc.mir.callable_storage_abi import (
    CallableStorageAbi,
    project_callable_storage_fields_for_abi,
)
from cyc.mir.ir import (
    MirFunction,
    MirInstr,
    MirModule,
    MirOperand,
    MirTypeObjectConstructorEntry,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessEntry,
    MirTypeObjectStaticWitnessTable,
    MirVar,
    Opcode,
)
from cyc.vref_abi import (
    is_vref_protocol_method_name,
    type_object_constructor_argument_key,
    type_object_constructor_helper_symbol,
    type_object_constructor_table_symbol,
    type_object_static_witness_table_symbol,
)


MODULE_INIT_FUNCTION_NAME = "__cy_module_init"
MODULE_FINI_FUNCTION_NAME = "__cy_module_fini"


@dataclass(frozen=True, slots=True)
class _CleanCallableContext:
    """一条线性 HIR 路径上已证明采用 clean callable storage 的名称集合。

    dataclass 只冻结集合之间的对应关系；
    lowering 仍按语句顺序更新集合内容。
    """

    callable_names: set[str]
    list_names: set[str] | None
    dict_names: set[str] | None
    set_names: set[str] | None
    tuple_names: set[str] | None
    array_names: set[str] | None
    list_iterator_names: set[str] | None
    set_iterator_names: set[str] | None
    tuple_iterator_names: set[str] | None
    array_iterator_names: set[str] | None
    dict_view_iterator_names: set[str] | None


@dataclass(frozen=True, slots=True)
class _LegacyCallableScanContext:
    """legacy callable target 扫描在当前 storage 边界上的类型与 ABI 约束。"""

    expected_type: HirType | None
    storage_abi: CallableStorageAbi | None
    is_callable_boundary: bool

    def child_abi(self, kind: str, index: int) -> CallableStorageAbi | None:
        """仅在当前 ABI kind 匹配时返回指定 child。"""

        if self.storage_abi is None or self.storage_abi.kind != kind:
            return None
        return self.storage_abi.child_at(kind, index)

    def child_allows_clean_callable(self, kind: str, index: int) -> bool:
        """报告指定 child 是否已经证明可使用 clean callable storage。"""

        child = self.child_abi(kind, index)
        return child is not None and child.has_clean_callable()


class FunctionLoweringMixin(ExceptionAbiContextMixin):
    """Lower function-shaped HIR declarations into MIR functions."""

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
                        member._owner_class_name = decl.name
                        methods.add(member.name)
                        methods.add(f"{decl.name}__{member.name}")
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
        lowered_function_names = {func.name for func in mir.functions}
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
        if getattr(decl, "_imported_dependency", False):
            return True
        origin_module = getattr(decl, "_origin_module_name", None)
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
            origin_module = getattr(decl, "_origin_module_name", None)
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
        class_key = (getattr(cls, "_origin_module_name", None), cls.name)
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

    def _function_signature(self, func: HirFunction, *, cls: HirClass | None = None) -> MirFunction:
        prev_current = getattr(self, "_current_func", None)
        prev_var_map = getattr(self, "_var_map", {})
        prev_by_ref = getattr(self, "_by_ref_capture_names", set())
        prev_exc_state = getattr(self, "_exc_state", None)
        self._var_map = {}
        self._by_ref_capture_names = set()

        return_type = self._function_effective_return_type(func)
        mf = MirFunction(name=self._lowered_function_name(func), return_type=return_type)
        self._configure_function_return_callable_abi(mf, func, return_type)
        if cls is not None:
            mf.is_method = True
            mf.binds_receiver = self._method_binds_receiver(func)
            self._configure_function_exception_abi_metadata(mf, func, is_method=True)
        else:
            self._configure_function_exception_abi_metadata(mf, func, is_method=False)
        self._current_func = mf
        if cls is not None:
            if mf.binds_receiver:
                self._append_method_self_param(func, cls.name)
                user_params = func.params[1:]
            else:
                user_params = func.params
            self._append_user_param_vars(user_params)
        else:
            self._append_capture_params(func)
            self._append_user_param_vars(func.params)
        self._current_func = prev_current
        self._var_map = prev_var_map
        self._by_ref_capture_names = prev_by_ref
        self._exc_state = prev_exc_state
        return mf

    def _configure_function_return_callable_abi(self, mf: MirFunction, func: HirFunction, return_type) -> None:
        if self._function_returns_clean_callable_value(func):
            mf.return_callable_abi = "clean"
        if (
            self._function_returns_clean_callable_list_value(func)
            or self._function_returns_clean_callable_dict_value(func)
            or self._function_returns_clean_callable_set_value(func)
            or self._function_returns_clean_callable_tuple_value(func)
            or self._function_returns_clean_callable_array_value(func)
            or self._function_returns_clean_callable_storage_value(func)
        ):
            mf.return_callable_storage_abi = self._callable_storage_abi_for_clean_signature(return_type)
        if self._function_returns_clean_callable_tuple_value(func):
            mf.return_tuple_elem_callable_abis = self._tuple_type_callable_abis_for_clean_signature(return_type)
        tuple_ref_inner_abis = self._tuple_type_ref_inner_callable_abis_for_clean_signature(return_type)
        if tuple_ref_inner_abis is not None:
            mf.return_tuple_elem_ref_inner_callable_abis = tuple_ref_inner_abis
        return_type = self._canonical_type(return_type)
        if (
            isinstance(return_type, (HirRefType, HirCrefType))
            and self._function_returns_clean_ref_callable_storage_value(func)
        ):
            inner_type = self._canonical_type(return_type.inner)
            inner_storage_abi = self._callable_storage_abi_for_clean_signature(inner_type)
            if inner_storage_abi is not None:
                mf.return_ref_inner_callable_storage_abi = inner_storage_abi
                projected = project_callable_storage_fields_for_abi(
                    self._callable_storage_abi_for_clean_signature(return_type)
                )
                if isinstance(inner_type, HirFuncType):
                    mf.return_ref_inner_callable_abi = projected.get("ref_inner_callable_abi")
                elif isinstance(inner_type, HirTupleType):
                    mf.return_ref_inner_tuple_elem_callable_abis = projected.get("ref_inner_tuple_elem_callable_abis")
                    mf.return_ref_inner_tuple_elem_list_elem_callable_abis = projected.get(
                        "ref_inner_tuple_elem_list_elem_callable_abis"
                    )
                    mf.return_ref_inner_tuple_elem_tuple_elem_callable_abis = projected.get(
                        "ref_inner_tuple_elem_tuple_elem_callable_abis"
                    )
                    mf.return_ref_inner_tuple_elem_dict_value_callable_abis = projected.get(
                        "ref_inner_tuple_elem_dict_value_callable_abis"
                    )

    def _iter_namespace_class_declarations(self, hir_module: HirModule):
        seen: set[int] = set()
        top_level_names = {
            decl.name
            for decl in hir_module.declarations
            if isinstance(decl, HirClass)
        }
        for decl in hir_module.declarations:
            if not isinstance(decl, HirModule):
                continue
            for nested in decl.declarations:
                if not isinstance(nested, HirClass):
                    continue
                if nested.name in top_level_names:
                    continue
                if id(nested) in seen:
                    continue
                seen.add(id(nested))
                yield nested

    def _lower_class_once(self, cls: HirClass, mir: MirModule) -> None:
        class_id = id(cls)
        class_key = (getattr(cls, "_origin_module_name", None), cls.name)
        if class_id in self._lowered_class_ids or class_key in self._lowered_class_keys:
            return
        self._lowered_class_ids.add(class_id)
        self._lowered_class_keys.add(class_key)
        self._lower_class(cls, mir)

    def _register_type_object_static_witness_table(self, *, target_name: str, method_name: str, cases) -> str:
        ordinal = self._type_object_static_witness_table_counter
        self._type_object_static_witness_table_counter += 1
        symbol = type_object_static_witness_table_symbol(
            target_name=target_name,
            method_name=method_name,
            ordinal=ordinal,
        )
        entries = []
        for actual_type, method in cases:
            entries.append(MirTypeObjectStaticWitnessEntry(
                actual_type_id=self._runtime_type_id(actual_type),
                function_name=self._lowered_function_name(method),
            ))
        self._type_object_static_witness_tables.append(MirTypeObjectStaticWitnessTable(
            symbol=symbol,
            target_name=target_name,
            method_name=method_name,
            entries=entries,
        ))
        return symbol

    def _register_type_object_constructor_table(self, *, target_name: str, cases) -> str:
        ordinal = self._type_object_constructor_table_counter
        self._type_object_constructor_table_counter += 1
        symbol = type_object_constructor_table_symbol(target_name=target_name, ordinal=ordinal)
        entries = []
        for case in cases:
            class_obj = case.get("class")
            class_name = class_obj.name if isinstance(class_obj, HirClass) else None
            ctor = case.get("ctor")
            ctor_name = None
            if isinstance(ctor, HirFunction):
                ctor_name = self._constructor_name(class_name, ctor) if class_name is not None else self._lowered_function_name(ctor)
            entries.append(MirTypeObjectConstructorEntry(
                actual_type_id=self._runtime_type_id(case["actual_type"]),
                result_index=int(case["result_index"]),
                constructor_name=ctor_name,
                class_name=class_name,
            ))
        self._type_object_constructor_tables.append(MirTypeObjectConstructorTable(
            symbol=symbol,
            target_name=target_name,
            entries=entries,
        ))
        return symbol

    def _enable_type_object_constructor_table_helpers(
        self,
        *,
        table_symbol: str,
        cases,
        arg_types: tuple,
        arg_callable_abis: tuple[str | None, ...] = (),
        arg_callable_storage_abis: tuple | None = None,
    ) -> None:
        for table in self._type_object_constructor_tables:
            if table.symbol != table_symbol:
                continue
            if len(table.entries) != len(cases):
                raise ValueError(f"type-object constructor table {table_symbol} case count changed")
            for entry, case in zip(table.entries, cases):
                class_obj = case.get("class")
                class_name = class_obj.name if isinstance(class_obj, HirClass) else entry.class_name
                if class_name is None:
                    raise ValueError(f"type-object constructor helper missing class name in {table_symbol}")
                entry.class_name = class_name
                entry.arg_types = tuple(arg_types)
                abi_tuple = tuple(arg_callable_abis) or tuple(None for _ in entry.arg_types)
                entry.arg_callable_abis = abi_tuple
                entry.arg_callable_storage_abis = tuple(arg_callable_storage_abis or ()) or tuple(
                    None for _ in entry.arg_types
                )
                entry.helper_name = type_object_constructor_helper_symbol(
                    module_name=getattr(class_obj, "_origin_module_name", None) or getattr(self, "_module_name", "module"),
                    actual_name=class_name,
                    arg_key=type_object_constructor_argument_key(
                        self._type_object_constructor_arg_key_items(entry)
                    ),
                )
            return
        raise ValueError(f"missing type-object constructor table {table_symbol}")

    def _type_object_constructor_arg_key_items(self, entry: MirTypeObjectConstructorEntry) -> tuple:
        storage_abis = tuple(getattr(entry, "arg_callable_storage_abis", ()) or ())
        abi_flags = tuple(getattr(entry, "arg_callable_abis", ()) or ())
        items = []
        for index, arg_type in enumerate(tuple(getattr(entry, "arg_types", ()) or ())):
            storage_abi = storage_abis[index] if index < len(storage_abis) else None
            abi_flag = abi_flags[index] if index < len(abi_flags) else None
            items.append((
                arg_type,
                storage_abi.describe() if storage_abi is not None else abi_flag,
            ))
        return tuple(items)

    def _lower_protocol_defaults(self, protocol: HirProtocol, mir: MirModule) -> None:
        for method in getattr(protocol, "_all_methods", protocol.methods):
            default_func = protocol_default_function(protocol, method)
            if default_func is not None:
                if default_func.name in self._lowered_protocol_default_names:
                    continue
                self._lowered_protocol_default_names.add(default_func.name)
                mir.functions.append(self._lower_function(default_func))

    def _collect_runtime_vref_method_names(self, hir_module: HirModule) -> set[str]:
        names: set[str] = set()
        for target in self._collect_runtime_vref_target_names(hir_module):
            target_cls = self._vref_class_for_target_name(target)
            if target_cls is not None:
                for cls in self._vref_runtime_classes_for_target(target_cls.name):
                    for method in self._vref_class_interface_methods_for_target_name(target):
                        resolved = self._vref_runtime_class_actual_method(cls, method)
                        if resolved is not None and self._vref_method_requires_legacy_actual_abi(resolved):
                            names.add(self._lowered_function_name(resolved))
        for protocol in getattr(self, "_protocols", {}).values():
            self._collect_runtime_vref_methods_for_protocol(protocol, names)
        return names

    def _collect_runtime_vref_reachable_method_names(self, hir_module: HirModule) -> set[str]:
        names: set[str] = set()
        for target in self._collect_runtime_vref_target_names(hir_module):
            target_cls = self._vref_class_for_target_name(target)
            if target_cls is not None:
                for cls in self._vref_runtime_classes_for_target(target_cls.name):
                    for method in self._vref_class_interface_methods_for_target_name(target):
                        resolved = self._vref_runtime_class_actual_method(cls, method)
                        if resolved is not None:
                            names.add(self._lowered_function_name(resolved))
        for protocol in getattr(self, "_protocols", {}).values():
            self._collect_runtime_vref_reachable_methods_for_protocol(protocol, names)
        return names

    def _prepare_vref_callable_param_abi_metadata(self, hir_module: HirModule) -> None:
        self._clear_vref_callable_param_abi_metadata(hir_module)
        for target in self._collect_runtime_vref_target_names(hir_module):
            target_cls = self._vref_class_for_target_name(target)
            if target_cls is not None:
                for method in self._vref_class_interface_methods_for_target_name(target):
                    actuals = []
                    for cls in self._vref_runtime_classes_for_target(target_cls.name):
                        resolved = self._vref_runtime_class_actual_method(cls, method)
                        if resolved is None:
                            continue
                        if cls.name == target and getattr(resolved, "is_interface_abi", False):
                            continue
                        actuals.append(resolved)
                    self._update_vref_callable_param_abi_metadata(method, actuals)
        for protocol in getattr(self, "_protocols", {}).values():
            protocol_type = HirUnresolvedType(name=protocol.name)
            runtime_class_names = set(getattr(protocol, "_runtime_class_names", []) or [])
            for keyed_names in (getattr(protocol, "_runtime_class_names_by_key", {}) or {}).values():
                runtime_class_names.update(keyed_names)
            for method in getattr(protocol, "_all_methods", protocol.methods):
                actuals = []
                for class_name in runtime_class_names:
                    cls = getattr(self, "_classes", {}).get(class_name)
                    if cls is None:
                        continue
                    resolved = self._runtime_vref_requirement_method(cls, protocol, method, protocol_type)
                    if resolved is not None:
                        actuals.append(resolved)
                self._update_vref_callable_param_abi_metadata(method, actuals)

    def _clear_vref_callable_param_abi_metadata(self, hir_module: HirModule) -> None:
        for decl in hir_module.declarations:
            if isinstance(decl, HirClass):
                for method in self._vref_class_interface_methods(decl):
                    if hasattr(method, "_vref_clean_callable_param_indices"):
                        delattr(method, "_vref_clean_callable_param_indices")
                for methods in (getattr(decl, "_vref_interface_methods_by_key", {}) or {}).values():
                    for method in methods:
                        if hasattr(method, "_vref_clean_callable_param_indices"):
                            delattr(method, "_vref_clean_callable_param_indices")
            elif isinstance(decl, HirProtocol):
                for method in getattr(decl, "_all_methods", decl.methods):
                    if hasattr(method, "_vref_clean_callable_param_indices"):
                        delattr(method, "_vref_clean_callable_param_indices")

    def _update_vref_callable_param_abi_metadata(
        self,
        interface_method: HirFunction,
        actual_methods: list[HirFunction],
    ) -> None:
        callable_indices = {
            index
            for index, param in enumerate(interface_method.params)
            if index != 0
            and not getattr(param, "is_args", False)
            and not getattr(param, "is_kwargs", False)
            and self._vref_param_type_can_use_clean_callable_storage_abi(
                param.type_annotation or getattr(param, "resolved_type", None)
            )
        }
        if not callable_indices:
            return
        clean_indices = set(callable_indices)
        if not actual_methods:
            clean_indices.clear()
        for actual in actual_methods:
            if not self._function_supports_zero_cost_fast_path(actual):
                clean_indices.clear()
                break
            for index in list(clean_indices):
                if (
                    index >= len(actual.params)
                    or not self._vref_param_type_can_use_clean_callable_storage_abi(
                        actual.params[index].type_annotation or getattr(actual.params[index], "resolved_type", None)
                    )
                    or repr(
                        self._canonical_type(
                            actual.params[index].type_annotation or getattr(actual.params[index], "resolved_type", None)
                        )
                    )
                    != repr(
                        self._canonical_type(
                            interface_method.params[index].type_annotation
                            or getattr(interface_method.params[index], "resolved_type", None)
                        )
                    )
                ):
                    clean_indices.discard(index)
        current = getattr(interface_method, "_vref_clean_callable_param_indices", None)
        if current is None:
            interface_method._vref_clean_callable_param_indices = clean_indices
        else:
            interface_method._vref_clean_callable_param_indices = set(current) & clean_indices

    def _vref_method_param_uses_clean_callable_abi(self, method: HirFunction, param_index: int) -> bool:
        return param_index in (getattr(method, "_vref_clean_callable_param_indices", None) or set())

    def _vref_param_type_can_use_clean_callable_storage_abi(self, typ) -> bool:
        return self._type_can_use_clean_callable_storage_context(typ)

    def _vref_method_requires_legacy_actual_abi(self, method: HirFunction) -> bool:
        return not self._function_supports_zero_cost_fast_path(method)

    def _vref_runtime_class_actual_method(
        self,
        actual_cls: HirClass,
        interface_method: HirFunction,
    ) -> HirFunction | None:
        impls_by_actual = getattr(interface_method, "_vref_impls_by_actual", {})
        resolved = impls_by_actual.get(actual_cls.name)
        if isinstance(resolved, HirFunction):
            return resolved
        if self._is_class_interface_method(interface_method) and not self._is_vref_protocol_method(interface_method):
            return None
        source = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in class_linearization(actual_cls, getattr(self, "_classes", {})):
            if current.scope is not None:
                overloads = current.scope.overloads.get(source)
                if overloads is not None:
                    candidates.extend(overloads.funcs)
            candidates.extend(
                member for member in getattr(current, "members", [])
                if (
                    isinstance(member, HirFunction)
                    and getattr(member, "_interface_slot_instance", False)
                    and (member.source_name or member.name) == source
                )
            )
        for candidate in reversed(candidates):
            if getattr(candidate, "is_ellipsis_body", False):
                continue
            if (
                getattr(candidate, "_duck_param_template", False)
                or getattr(candidate, "_generic_template", False)
                or getattr(candidate, "_class_constraint_param_template", False)
                or getattr(candidate, "_union_param_template", False)
            ):
                continue
            if self._vref_method_accepts_interface_call(candidate, interface_method):
                return candidate
        return None

    def _is_class_interface_method(self, method: HirFunction) -> bool:
        return getattr(method, "_owner_class_name", None) is not None or getattr(method, "_owner_class_base_name", None) is not None

    def _is_vref_protocol_method(self, method: HirFunction) -> bool:
        return is_vref_protocol_method_name(method.source_name or method.name)

    def _collect_runtime_vref_target_names(self, hir_module: HirModule) -> set[str]:
        names: set[str] = set()
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                self._collect_runtime_vref_target_names_from_function(decl, names)
            elif isinstance(decl, HirClass):
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        self._collect_runtime_vref_target_names_from_function(member, names)
                    elif isinstance(member, HirVarDecl):
                        self._collect_runtime_vref_target_names_from_type(
                            member.type_annotation or getattr(member, "resolved_type", None),
                            names,
                        )
            elif isinstance(decl, HirVarDecl):
                self._collect_runtime_vref_target_names_from_type(decl.type_annotation or decl.resolved_type, names)
                if decl.initializer is not None:
                    self._collect_runtime_vref_target_names_from_expr(decl.initializer, names)
        return names

    def _collect_runtime_vref_target_names_from_function(self, func: HirFunction, names: set[str]) -> None:
        self._collect_runtime_vref_target_names_from_type(func.return_type, names)
        for param in func.params:
            self._collect_runtime_vref_target_names_from_type(param.type_annotation or getattr(param, "resolved_type", None), names)
        for stmt in self._walk_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                self._collect_runtime_vref_target_names_from_type(stmt.type_annotation or stmt.resolved_type, names)
            for expr in self._stmt_expressions(stmt):
                self._collect_runtime_vref_target_names_from_expr(expr, names)

    def _collect_runtime_vref_target_names_from_expr(self, expr: HirExpression, names: set[str]) -> None:
        for node in self._walk_expressions(expr):
            self._collect_runtime_vref_target_names_from_type(getattr(node, "resolved_type", None), names)
            target_type = getattr(node, "target_type", None)
            if target_type is not None:
                self._collect_runtime_vref_target_names_from_type(target_type, names)

    def _collect_runtime_vref_target_names_from_type(self, typ: HirType | None, names: set[str]) -> None:
        typ = self._canonical_type(typ)
        if typ is None:
            return
        if isinstance(typ, HirVrefType):
            inner = self._canonical_type(typ.inner)
            if isinstance(inner, HirUnresolvedType):
                names.add(inner.name)
            elif isinstance(inner, HirConstrainedProtocolType):
                key = self._protocol_runtime_key(inner)
                if key is not None:
                    names.add(key)
            self._collect_runtime_vref_target_names_from_type(inner, names)
            return
        if isinstance(typ, HirTypeObjectType):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, (HirRefType, HirCrefType)):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, HirArrayType):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, (HirListType, HirSetType)):
            self._collect_runtime_vref_target_names_from_type(typ.inner, names)
        elif isinstance(typ, HirDictType):
            self._collect_runtime_vref_target_names_from_type(typ.key, names)
            self._collect_runtime_vref_target_names_from_type(typ.value, names)
        elif isinstance(typ, HirTupleType):
            for element in typ.elements:
                self._collect_runtime_vref_target_names_from_type(element, names)
        elif is_variant_family_type(typ):
            for member in typ.members:
                self._collect_runtime_vref_target_names_from_type(member, names)
        elif isinstance(typ, HirFuncType):
            self._collect_runtime_vref_target_names_from_type(typ.return_type, names)
            for param in typ.params:
                self._collect_runtime_vref_target_names_from_type(param, names)

    def _vref_class_interface_methods(self, cls: HirClass) -> list[HirFunction]:
        methods: list[HirFunction] = []
        index_by_key: dict[tuple, int] = {}
        for current in reversed(self._class_inheritance_chain(cls)):
            if getattr(current, "scope", None) is None:
                for member in current.members:
                    if isinstance(member, HirFunction) and self._is_class_vref_surface_method(member):
                        key = self._class_vref_surface_key(member)
                        if key in index_by_key:
                            methods[index_by_key[key]] = member
                        else:
                            index_by_key[key] = len(methods)
                            methods.append(member)
                continue
            for overloads in current.scope.overloads.values():
                for member in overloads.funcs:
                    if self._is_class_vref_surface_method(member):
                        key = self._class_vref_surface_key(member)
                        if key in index_by_key:
                            methods[index_by_key[key]] = member
                        else:
                            index_by_key[key] = len(methods)
                            methods.append(member)
        return methods

    def _is_class_vref_surface_method(self, method: HirFunction) -> bool:
        name = method.source_name or method.name
        if name in {"__init__", "__del__"}:
            return False
        if decorators_mark_staticmethod(getattr(method, "decorator_calls", [])):
            return False
        return bool(getattr(method, "is_interface_abi", False) or is_vref_protocol_method_name(name))

    def _class_vref_surface_key(self, method: HirFunction) -> tuple:
        value_params = method.params[1:] if method.params and method.params[0].name == "self" else method.params
        return (
            method.source_name or method.name,
            self._class_vref_receiver_key(method),
            tuple(self._class_vref_type_key(self._vref_param_declared_type(param)) for param in value_params),
            self._class_vref_type_key(method.return_type),
        )

    def _class_vref_receiver_key(self, method: HirFunction) -> str:
        if decorators_mark_staticmethod(getattr(method, "decorator_calls", [])):
            return "static"
        if decorators_mark_const_method(getattr(method, "decorator_calls", [])):
            return "cref"
        return "ref"

    def _class_vref_type_key(self, typ: HirType | None) -> str:
        if typ is None:
            return "None"
        return repr(self._normalize_vref_type_for_key(typ))

    def _vref_class_for_target_name(self, target_name: str) -> HirClass | None:
        classes = getattr(self, "_classes", {})
        cls = classes.get(target_name)
        if cls is not None:
            return cls
        for candidate in classes.values():
            if target_name in (getattr(candidate, "_vref_interface_methods_by_key", {}) or {}):
                return candidate
        return None

    def _vref_class_interface_methods_for_target_name(self, target_name: str) -> list[HirFunction]:
        cls = self._vref_class_for_target_name(target_name)
        if cls is None:
            return []
        methods_by_key = getattr(cls, "_vref_interface_methods_by_key", {}) or {}
        if target_name in methods_by_key:
            return list(methods_by_key[target_name])
        return self._vref_class_interface_methods(cls)

    def _vref_runtime_classes_for_target(self, target_name: str) -> list[HirClass]:
        result: list[HirClass] = []
        for cls in getattr(self, "_classes", {}).values():
            if cls.name == target_name or self._class_derives_from(cls, target_name):
                result.append(cls)
        return result

    def _class_derives_from(self, cls: HirClass, base_name: str) -> bool:
        seen: set[str] = set()
        stack = list(direct_nominal_base_names(cls))
        while stack:
            current_name = stack.pop()
            if current_name in seen:
                continue
            if current_name == base_name:
                return True
            seen.add(current_name)
            current = getattr(self, "_classes", {}).get(current_name)
            if current is not None:
                stack.extend(direct_nominal_base_names(current))
        return False

    def _class_inheritance_chain(self, cls: HirClass) -> list[HirClass]:
        ordered: list[HirClass] = []
        seen: set[str] = set()

        def visit(current: HirClass) -> None:
            if current.name in seen:
                return
            seen.add(current.name)
            for base_name in direct_nominal_base_names(current):
                base = getattr(self, "_classes", {}).get(base_name)
                if base is not None:
                    visit(base)
            ordered.append(current)

        visit(cls)
        return ordered

    def _collect_runtime_vref_methods_for_protocol(self, protocol: HirProtocol, names: set[str]) -> None:
        protocol_type = HirUnresolvedType(name=protocol.name)
        runtime_class_names = set(getattr(protocol, "_runtime_class_names", []) or [])
        for keyed_names in (getattr(protocol, "_runtime_class_names_by_key", {}) or {}).values():
            runtime_class_names.update(keyed_names)
        for class_name in runtime_class_names:
            cls = getattr(self, "_classes", {}).get(class_name)
            if cls is None:
                continue
            for method in getattr(protocol, "_all_methods", protocol.methods):
                resolved = self._runtime_vref_requirement_method(cls, protocol, method, protocol_type)
                if resolved is not None and self._vref_method_requires_legacy_actual_abi(resolved):
                    names.add(self._lowered_function_name(resolved))

    def _collect_runtime_vref_reachable_methods_for_protocol(self, protocol: HirProtocol, names: set[str]) -> None:
        protocol_type = HirUnresolvedType(name=protocol.name)
        runtime_class_names = set(getattr(protocol, "_runtime_class_names", []) or [])
        for keyed_names in (getattr(protocol, "_runtime_class_names_by_key", {}) or {}).values():
            runtime_class_names.update(keyed_names)
        for class_name in runtime_class_names:
            cls = getattr(self, "_classes", {}).get(class_name)
            if cls is None:
                continue
            for method in getattr(protocol, "_all_methods", protocol.methods):
                resolved = self._runtime_vref_requirement_method(cls, protocol, method, protocol_type)
                if resolved is not None:
                    names.add(self._lowered_function_name(resolved))

    def _runtime_vref_requirement_method(
        self,
        cls: HirClass,
        protocol: HirProtocol,
        method,
        protocol_type: HirType,
    ) -> HirFunction | None:
        resolver = getattr(self, "_resolve_protocol_requirement", None)
        if resolver is None:
            return None
        bindings_for_class = getattr(self, "_protocol_associated_type_bindings_for_class", None)
        if bindings_for_class is None:
            bindings = {}
        else:
            bindings = bindings_for_class(protocol, cls)
        try:
            return resolver(cls, method, bindings)
        except Exception:
            return None

    def _collect_legacy_callable_storage_target_names(self, hir_module: HirModule) -> set[str]:
        """Collect runtime callable targets that still require legacy storage ABI."""
        names: set[str] = set()
        functions = self._all_runtime_callable_scan_functions(hir_module)
        for func in functions:
            runtime_callable_names = self._runtime_callable_local_names(func)
            for stmt in self._walk_statements(func.body):
                self._collect_legacy_callable_storage_target_names_from_stmt(
                    stmt,
                    names,
                    current_func=func,
                    runtime_callable_names=runtime_callable_names,
                )
        for decl in hir_module.declarations:
            if isinstance(decl, HirVarDecl):
                self._collect_legacy_callable_storage_target_names_from_var_decl(decl, names)
        return names

    def _all_runtime_callable_scan_functions(self, hir_module: HirModule) -> list[HirFunction]:
        functions: list[HirFunction] = []
        for decl in hir_module.declarations:
            if isinstance(decl, HirFunction):
                functions.append(decl)
                continue
            if isinstance(decl, HirClass):
                for member in decl.members:
                    if isinstance(member, HirFunction):
                        functions.append(member)
                continue
            if isinstance(decl, HirProtocol):
                functions.extend(
                    default
                    for method in getattr(decl, "_all_methods", decl.methods)
                    for default in [protocol_default_function(decl, method)]
                    if default is not None
                )
        return functions

    def _runtime_callable_local_names(self, func: HirFunction) -> set[str]:
        names = {
            param.name
            for param in getattr(func, "params", [])
            if isinstance(self._canonical_type(param.type_annotation or getattr(param, "resolved_type", None)), HirFuncType)
        }
        for stmt in self._walk_statements(func.body):
            if isinstance(stmt, HirVarDecl) and isinstance(
                self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None)),
                HirFuncType,
            ):
                if stmt.type_annotation is not None or getattr(stmt, "_function_alias", None) is None:
                    names.add(stmt.name)
        return names

    def _collect_legacy_callable_storage_target_names_from_stmt(
        self,
        stmt,
        names: set[str],
        *,
        current_func: HirFunction | None = None,
        runtime_callable_names: set[str] | None = None,
    ) -> None:
        if isinstance(stmt, HirVarDecl):
            self._collect_legacy_callable_storage_target_names_from_var_decl(
                stmt,
                names,
                runtime_callable_names=runtime_callable_names,
            )
        elif isinstance(stmt, HirAssign):
            self._collect_legacy_callable_storage_target_names_from_expr(stmt.target, names)
            self._collect_legacy_callable_storage_target_names_from_expr(
                stmt.value,
                names,
                expected_type=self._runtime_callable_assignment_target_type(stmt.target, current_func),
            )
        elif isinstance(stmt, HirReturn) and stmt.value is not None:
            self._collect_legacy_callable_storage_target_names_from_expr(
                stmt.value,
                names,
                expected_type=getattr(current_func, "return_type", None),
            )
        else:
            for expr in self._stmt_expressions(stmt):
                self._collect_legacy_callable_storage_target_names_from_expr(expr, names)

    def _collect_legacy_callable_storage_target_names_from_var_decl(
        self,
        decl: HirVarDecl,
        names: set[str],
        *,
        runtime_callable_names: set[str] | None = None,
    ) -> None:
        if decl.initializer is None:
            return
        if getattr(decl, "_function_alias", None) is not None and not self._function_alias_decl_is_runtime_value(
            decl,
            runtime_callable_names=runtime_callable_names,
        ):
            return
        target_type = self._canonical_type(decl.type_annotation or getattr(decl, "resolved_type", None))
        self._collect_legacy_callable_storage_target_names_from_expr(
            decl.initializer,
            names,
            expected_type=target_type,
        )

    def _runtime_callable_assignment_target_type(
        self,
        target: HirExpression,
        current_func: HirFunction | None,
    ) -> HirType | None:
        target_type = getattr(target, "resolved_type", None)
        if target_type is not None:
            return target_type
        if isinstance(target, HirNameRef) and isinstance(target.resolved_def, HirVarDecl):
            return target.resolved_def.type_annotation or getattr(target.resolved_def, "resolved_type", None)
        if isinstance(target, HirNameRef) and current_func is not None:
            for stmt in self._walk_statements(current_func.body):
                if isinstance(stmt, HirVarDecl) and stmt.name == target.name:
                    return stmt.type_annotation or getattr(stmt, "resolved_type", None)
        return None

    def _function_alias_decl_is_runtime_value(
        self,
        decl: HirVarDecl,
        *,
        runtime_callable_names: set[str] | None = None,
    ) -> bool:
        target = getattr(decl, "_function_alias", None)
        if not isinstance(target, HirFunction):
            return False
        if runtime_callable_names is not None and decl.name in runtime_callable_names:
            return True
        if getattr(target, "captured_vars", None):
            return True
        if decl.type_annotation is None and self._function_alias_has_duck_params(target):
            return False
        return decl.type_annotation is not None and isinstance(self._canonical_type(decl.type_annotation), HirFuncType)

    def _function_alias_has_duck_params(self, target: HirFunction) -> bool:
        return any(
            param.type_annotation is None
            for param in target.params
            if not param.is_args and not param.is_kwargs
        )

    def _collect_legacy_callable_storage_target_names_from_expr(
        self,
        expr: HirExpression,
        names: set[str],
        *,
        expected_type: HirType | None = None,
        allow_clean_callable: bool = True,
    ) -> None:
        context = self._legacy_callable_scan_context(
            expr,
            expected_type,
            allow_clean_callable=allow_clean_callable,
        )

        # 第一步：callable 边界先记录无法使用 clean ABI 的静态函数目标。
        if context.is_callable_boundary:
            self._collect_legacy_callable_boundary_target(expr, names)

        # 第二步：storage 构造按 child 规则递归，处理后不再重复遍历后代。
        if isinstance(expr, HirListLiteral):
            element_expected = (
                context.expected_type.inner
                if isinstance(context.expected_type, (HirListType, HirSetType))
                else None
            )
            self._collect_legacy_callable_storage_target_names_from_sequence(
                expr.elements,
                names,
                element_expected=element_expected,
                context=context,
                storage_kind="list",
            )
            return
        if isinstance(expr, HirTupleLiteral):
            self._collect_legacy_callable_storage_target_names_from_tuple(expr, names, context)
            return
        if isinstance(expr, HirSetLiteral):
            element_expected = (
                context.expected_type.inner
                if isinstance(context.expected_type, HirSetType)
                else None
            )
            self._collect_legacy_callable_storage_target_names_from_sequence(
                expr.elements,
                names,
                element_expected=element_expected,
                context=context,
                storage_kind="set",
            )
            return
        if isinstance(expr, HirArrayConsExpr):
            element_expected = (
                context.expected_type.inner
                if isinstance(context.expected_type, HirArrayType)
                else expr.element_type
            )
            self._collect_legacy_callable_storage_target_names_from_sequence(
                expr.elements,
                names,
                element_expected=element_expected,
                context=context,
                storage_kind="array",
            )
            return
        if isinstance(expr, HirDictLiteral):
            self._collect_legacy_callable_storage_target_names_from_dict(expr, names, context)
            return
        if isinstance(expr, HirVariantConsExpr):
            self._collect_legacy_callable_storage_target_names_from_variant(expr, names, context)
            return
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            self._collect_legacy_callable_storage_target_names_from_reference(expr, names, context)
            return
        if isinstance(expr, HirCrefLoadExpr):
            self._collect_legacy_callable_storage_target_names_from_cref_load(expr, names, context)
            return

        # 第三步：call/new 消费 resolved metadata；非 callable 值再兜底遍历后代。
        if isinstance(expr, HirCall):
            self._collect_legacy_callable_storage_target_names_from_call(expr, names)
        if isinstance(expr, HirNewExpr):
            self._collect_legacy_callable_storage_target_names_from_new(expr, names)
        if context.is_callable_boundary:
            return
        for node in self._walk_expressions(expr):
            if node is expr:
                continue
            self._collect_legacy_callable_storage_target_names_from_expr(node, names)

    def _legacy_callable_scan_context(
        self,
        expr: HirExpression,
        expected_type: HirType | None,
        *,
        allow_clean_callable: bool,
    ) -> _LegacyCallableScanContext:
        """规范化当前表达式的期望类型，并建立递归 storage 扫描约束。"""

        normalized_expected = self._canonical_type(expected_type)
        is_callable_boundary = isinstance(normalized_expected, HirFuncType)
        if normalized_expected is None:
            normalized_expected = self._canonical_type(getattr(expr, "resolved_type", None))
        storage_abi = (
            self._callable_storage_abi_for_clean_signature(normalized_expected)
            if allow_clean_callable
            else None
        )
        return _LegacyCallableScanContext(
            expected_type=normalized_expected,
            storage_abi=storage_abi,
            is_callable_boundary=is_callable_boundary,
        )

    def _collect_legacy_callable_boundary_target(
        self,
        expr: HirExpression,
        names: set[str],
    ) -> None:
        """记录当前 callable 边界上必须保留 legacy storage 的静态函数目标。"""

        target = getattr(expr, "_function_value_target", None)
        if not isinstance(target, HirFunction) and isinstance(expr, HirNameRef):
            if isinstance(expr.resolved_def, HirFunction):
                target = expr.resolved_def
            elif isinstance(expr.resolved_def, HirVarDecl):
                target = getattr(expr.resolved_def, "_function_alias", None)
        if isinstance(target, HirFunction) and not self._callable_target_can_use_clean_abi(target):
            names.add(self._lowered_function_name(target))

    def _collect_legacy_callable_storage_target_names_from_tuple(
        self,
        expr: HirTupleLiteral,
        names: set[str],
        context: _LegacyCallableScanContext,
    ) -> None:
        """按 tuple 下标传播期望类型与对应 child ABI。"""

        expected_elements = (
            context.expected_type.elements
            if isinstance(context.expected_type, HirTupleType)
            else []
        )
        for index, element in enumerate(expr.elements):
            self._collect_legacy_callable_storage_target_names_from_expr(
                element,
                names,
                expected_type=(
                    expected_elements[index] if index < len(expected_elements) else None
                ),
                allow_clean_callable=context.child_allows_clean_callable("tuple", index),
            )

    def _collect_legacy_callable_storage_target_names_from_dict(
        self,
        expr: HirDictLiteral,
        names: set[str],
        context: _LegacyCallableScanContext,
    ) -> None:
        """分别按 key 与 value 的 storage 约束扫描 dict literal。"""

        key_expected = (
            context.expected_type.key
            if isinstance(context.expected_type, HirDictType)
            else None
        )
        value_expected = (
            context.expected_type.value
            if isinstance(context.expected_type, HirDictType)
            else None
        )
        value_allows_clean = context.child_allows_clean_callable("dict_value", 0)
        for key, value in expr.entries:
            self._collect_legacy_callable_storage_target_names_from_expr(
                key,
                names,
                expected_type=key_expected,
                allow_clean_callable=False,
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                value,
                names,
                expected_type=value_expected,
                allow_clean_callable=value_allows_clean,
            )

    def _collect_legacy_callable_storage_target_names_from_variant(
        self,
        expr: HirVariantConsExpr,
        names: set[str],
        context: _LegacyCallableScanContext,
    ) -> None:
        """按已选择的 variant member 传播类型与 child ABI。"""

        selected_index = getattr(expr, "selected_index", None)
        variant_type = (
            context.expected_type
            if is_variant_family_type(context.expected_type)
            else expr.variant_type
        )
        member_expected = (
            variant_type.members[selected_index]
            if is_variant_family_type(variant_type)
            and selected_index is not None
            and 0 <= selected_index < len(variant_type.members)
            else None
        )
        allow_clean_callable = (
            context.child_allows_clean_callable("variant", selected_index)
            if selected_index is not None
            else False
        )
        self._collect_legacy_callable_storage_target_names_from_expr(
            expr.value,
            names,
            expected_type=member_expected,
            allow_clean_callable=allow_clean_callable,
        )

    def _collect_legacy_callable_storage_target_names_from_reference(
        self,
        expr: HirRefExpr | HirCrefExpr,
        names: set[str],
        context: _LegacyCallableScanContext,
    ) -> None:
        """将 ref/cref storage 的 inner 类型与 ABI 传播给目标表达式。"""

        target_expected = (
            context.expected_type.inner
            if isinstance(context.expected_type, (HirRefType, HirCrefType))
            else None
        )
        self._collect_legacy_callable_storage_target_names_from_expr(
            expr.target,
            names,
            expected_type=target_expected,
            allow_clean_callable=context.child_allows_clean_callable("ref", 0),
        )

    def _collect_legacy_callable_storage_target_names_from_cref_load(
        self,
        expr: HirCrefLoadExpr,
        names: set[str],
        context: _LegacyCallableScanContext,
    ) -> None:
        """把 cref load 的结果约束还原为 source cref storage 约束。"""

        source_expected = (
            HirCrefType(inner=context.expected_type)
            if context.expected_type is not None
            else None
        )
        self._collect_legacy_callable_storage_target_names_from_expr(
            expr.source,
            names,
            expected_type=source_expected,
            allow_clean_callable=(
                context.storage_abi is not None
                and context.storage_abi.has_clean_callable()
            ),
        )

    def _collect_legacy_callable_storage_target_names_from_sequence(
        self,
        elements: list[HirExpression],
        names: set[str],
        *,
        element_expected: HirType | None,
        context: _LegacyCallableScanContext,
        storage_kind: str,
    ) -> None:
        """按同一元素 ABI 递归扫描 list、set 或 array literal。"""

        allow_clean_callable = context.child_allows_clean_callable(storage_kind, 0)
        for element in elements:
            self._collect_legacy_callable_storage_target_names_from_expr(
                element,
                names,
                expected_type=element_expected,
                allow_clean_callable=allow_clean_callable,
            )

    def _collect_legacy_callable_storage_target_names_from_call(self, expr: HirCall, names: set[str]) -> None:
        if self._collect_legacy_callable_storage_target_names_from_vref_call(expr, names):
            return
        targets = self._call_target_functions(expr)
        target_skip_self: list[tuple[HirFunction, bool]] = [(target, False) for target in targets]
        if not target_skip_self:
            resolved = self._resolved_constructor_for_call(expr)
            if isinstance(resolved, HirFunction):
                target_skip_self.append((resolved, True))
        if not target_skip_self:
            return
        for resolved, skip_self in target_skip_self:
            self._collect_legacy_callable_storage_target_names_from_call_target(
                expr,
                names,
                resolved,
                skip_self=skip_self,
            )

    def _collect_legacy_callable_storage_target_names_from_call_target(
        self,
        expr: HirCall,
        names: set[str],
        resolved: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        allow_clean_callable = self._call_site_uses_clean_value_param_abi(resolved)
        params = [
            param for param in getattr(resolved, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = 1 if (
            params
            and getattr(params[0], "name", None) == "self"
            and (skip_self or len(params) == len(expr.args) + 1)
        ) else 0
        supplied_param_indices: set[int] = set()
        for index, arg in enumerate(expr.args):
            param_index = index + receiver_offset
            supplied_param_indices.add(param_index)
            expected = (
                params[param_index].type_annotation or getattr(params[param_index], "resolved_type", None)
                if param_index < len(params)
                else None
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            expected = next(
                (
                    param.type_annotation or getattr(param, "resolved_type", None)
                    for param in params
                    if param.name == name
                ),
                None,
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        for param_index, param in enumerate(params):
            if param_index in supplied_param_indices or param.name in kwargs:
                continue
            if param.default is None:
                continue
            expected = param.type_annotation or getattr(param, "resolved_type", None)
            self._collect_legacy_callable_storage_target_names_from_expr(
                param.default,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )

    def _collect_legacy_callable_storage_target_names_from_vref_call(self, expr: HirCall, names: set[str]) -> bool:
        callee = getattr(expr, "callee", None)
        if not isinstance(callee, HirAttr):
            return False
        receiver_type = self._canonical_type(getattr(callee.obj, "resolved_type", None))
        if not isinstance(receiver_type, HirVrefType):
            return False
        method = getattr(expr, "resolved_func", None)
        if not isinstance(method, HirFunction):
            return True
        params = [
            param for param in getattr(method, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = 1 if params and getattr(params[0], "name", None) == "self" else 0
        supplied_param_indices: set[int] = set()
        for index, arg in enumerate(expr.args):
            param_index = index + receiver_offset
            supplied_param_indices.add(param_index)
            expected = (
                params[param_index].type_annotation or getattr(params[param_index], "resolved_type", None)
                if param_index < len(params)
                else None
            )
            allow_clean_callable = (
                self._vref_dynamic_call_can_use_clean_abi(expr)
                and self._vref_method_param_uses_clean_callable_abi(method, param_index)
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            expected = next(
                (
                    (index, param.type_annotation or getattr(param, "resolved_type", None))
                    for index, param in enumerate(params)
                    if param.name == name
                ),
                (None, None),
            )
            param_index, expected = expected
            allow_clean_callable = (
                param_index is not None
                and self._vref_dynamic_call_can_use_clean_abi(expr)
                and self._vref_method_param_uses_clean_callable_abi(method, param_index)
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        for param_index, param in enumerate(params):
            if param_index < receiver_offset:
                continue
            if param_index in supplied_param_indices or param.name in kwargs:
                continue
            if param.default is None:
                continue
            expected = param.type_annotation or getattr(param, "resolved_type", None)
            allow_clean_callable = (
                self._vref_dynamic_call_can_use_clean_abi(expr)
                and self._vref_method_param_uses_clean_callable_abi(method, param_index)
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                param.default,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        return True

    def _collect_legacy_callable_storage_target_names_from_new(self, expr: HirNewExpr, names: set[str]) -> None:
        ctor = getattr(expr, "resolved_ctor", None)
        if not isinstance(ctor, HirFunction):
            return
        allow_clean_callable = self._function_supports_zero_cost_fast_path(ctor)
        params = [
            param for param in getattr(ctor, "params", [])
            if not getattr(param, "is_args", False) and not getattr(param, "is_kwargs", False)
        ]
        receiver_offset = 1 if params and getattr(params[0], "name", None) == "self" else 0
        supplied_param_indices: set[int] = set()
        for index, arg in enumerate(expr.args):
            param_index = index + receiver_offset
            supplied_param_indices.add(param_index)
            expected = (
                params[param_index].type_annotation or getattr(params[param_index], "resolved_type", None)
                if param_index < len(params)
                else None
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            expected = next(
                (
                    param.type_annotation or getattr(param, "resolved_type", None)
                    for param in params
                    if param.name == name
                ),
                None,
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        for param_index, param in enumerate(params):
            if param_index < receiver_offset:
                continue
            if param_index in supplied_param_indices or param.name in kwargs:
                continue
            if param.default is None:
                continue
            expected = param.type_annotation or getattr(param, "resolved_type", None)
            self._collect_legacy_callable_storage_target_names_from_expr(
                param.default,
                names,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )

    def _callable_target_can_use_clean_abi(self, target: HirFunction | None) -> bool:
        if not isinstance(target, HirFunction):
            return False
        if getattr(self, "_force_legacy_callable_value_stack", None):
            return False
        if not self._captured_values_support_zero_cost_fast_path(target, allow_by_ref=True):
            return False
        return True

    def _captured_values_support_zero_cost_fast_path(
        self,
        func: HirFunction,
        *,
        allow_by_ref: bool = False,
    ) -> bool:
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        if by_ref_ids and not allow_by_ref:
            return False
        for captured in getattr(func, "captured_vars", []) or []:
            captured_type = captured.type_annotation or getattr(captured, "resolved_type", None)
            if id(captured) in by_ref_ids:
                captured_type = HirRefType(inner=captured_type)
            if self._type_can_use_clean_callable_storage_context(captured_type):
                continue
            if not self._type_supports_zero_cost_fast_path(captured_type):
                return False
        return True

    def _function_returns_clean_callable_value(self, func: HirFunction) -> bool:
        if not isinstance(func.return_type, HirFuncType):
            return False
        clean_locals: set[str] = self._clean_callable_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(stmt.initializer, clean_locals):
                        clean_locals.add(stmt.name)
                    else:
                        clean_locals.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_locals and not self._expr_is_clean_callable_value(stmt.value, clean_locals):
                    clean_locals.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_value(stmt.value, clean_locals):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_list_value(self, func: HirFunction) -> bool:
        return_type = self._canonical_type(getattr(func, "return_type", None))
        if not self._type_is_top_level_callable_list(return_type):
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_list_names: set[str] = self._clean_callable_list_param_names(func)
        clean_callable_tuple_names: set[str] = self._clean_callable_tuple_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                if self._list_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_list_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_list_names.add(stmt.name)
                else:
                    clean_callable_list_names.discard(stmt.name)
                if self._tuple_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.add(stmt.name)
                else:
                    clean_callable_tuple_names.discard(stmt.name)
                decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(stmt.initializer, clean_callable_names):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value(stmt.value, clean_callable_names):
                    clean_callable_names.discard(target_name)
                if target_name in clean_callable_list_names and not self._expr_is_clean_callable_list_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_list_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_list_names.discard(target_name)
                if target_name in clean_callable_tuple_names and not self._expr_is_clean_callable_tuple_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_list_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_list_names,
                    clean_callable_tuple_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_dict_value(self, func: HirFunction) -> bool:
        return_type = self._canonical_type(getattr(func, "return_type", None))
        if not self._type_is_top_level_callable_dict_value(return_type):
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_list_names: set[str] = self._clean_callable_list_param_names(func)
        clean_callable_dict_names: set[str] = self._clean_callable_dict_param_names(func)
        clean_callable_tuple_names: set[str] = self._clean_callable_tuple_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                if self._dict_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_list_names=clean_callable_list_names,
                    clean_dict_names=clean_callable_dict_names,
                    clean_tuple_names=clean_callable_tuple_names,
                ):
                    clean_callable_dict_names.add(stmt.name)
                else:
                    clean_callable_dict_names.discard(stmt.name)
                if self._tuple_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.add(stmt.name)
                else:
                    clean_callable_tuple_names.discard(stmt.name)
                decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(stmt.initializer, clean_callable_names):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value(stmt.value, clean_callable_names):
                    clean_callable_names.discard(target_name)
                if target_name in clean_callable_dict_names and not self._expr_is_clean_callable_dict_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_dict_names,
                    clean_callable_tuple_names,
                    clean_callable_list_names,
                ):
                    clean_callable_dict_names.discard(target_name)
                if target_name in clean_callable_tuple_names and not self._expr_is_clean_callable_tuple_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_dict_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_dict_names,
                    clean_callable_tuple_names,
                    clean_callable_list_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_set_value(self, func: HirFunction) -> bool:
        return_type = self._canonical_type(getattr(func, "return_type", None))
        if not self._type_is_top_level_callable_set(return_type):
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_set_names: set[str] = self._clean_callable_set_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                if self._set_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_set_names,
                ):
                    clean_callable_set_names.add(stmt.name)
                else:
                    clean_callable_set_names.discard(stmt.name)
                decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(stmt.initializer, clean_callable_names):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value(stmt.value, clean_callable_names):
                    clean_callable_names.discard(target_name)
                if target_name in clean_callable_set_names and not self._expr_is_clean_callable_set_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_set_names,
                ):
                    clean_callable_set_names.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_set_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_set_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_array_value(self, func: HirFunction) -> bool:
        return_type = self._canonical_type(getattr(func, "return_type", None))
        if not self._type_is_top_level_callable_array(return_type):
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_array_names: set[str] = self._clean_callable_array_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                if self._array_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_array_names,
                ):
                    clean_callable_array_names.add(stmt.name)
                else:
                    clean_callable_array_names.discard(stmt.name)
                decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(stmt.initializer, clean_callable_names):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value(stmt.value, clean_callable_names):
                    clean_callable_names.discard(target_name)
                if target_name in clean_callable_array_names and not self._expr_is_clean_callable_array_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_array_names,
                ):
                    clean_callable_array_names.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_array_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_array_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_tuple_value(self, func: HirFunction) -> bool:
        if not self._type_is_top_level_callable_tuple(getattr(func, "return_type", None)):
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_callable_tuple_names: set[str] = self._clean_callable_tuple_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                if self._tuple_decl_uses_clean_callable_storage(
                    stmt,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.add(stmt.name)
                else:
                    clean_callable_tuple_names.discard(stmt.name)
                decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(stmt.initializer, clean_callable_names):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value(stmt.value, clean_callable_names):
                    clean_callable_names.discard(target_name)
                if target_name in clean_callable_tuple_names and not self._expr_is_clean_callable_tuple_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    clean_callable_tuple_names.discard(target_name)
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_tuple_value(
                    stmt.value,
                    clean_callable_names,
                    clean_callable_tuple_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _function_returns_clean_callable_storage_value(self, func: HirFunction) -> bool:
        return_type = self._canonical_type(getattr(func, "return_type", None))
        expected = self._callable_storage_abi_for_clean_signature(return_type)
        if expected is None or getattr(expected, "kind", None) in {"callable", "ref"}:
            return False
        clean_callable_names: set[str] = self._clean_callable_param_names(func)
        clean_storage_names = self._clean_callable_storage_param_names_by_abi(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirVarDecl):
                decl_type = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
                decl_abi = self._callable_storage_abi_for_clean_signature(decl_type)
                if (
                    decl_abi is not None
                    and getattr(decl_abi, "kind", None) not in {"callable", "ref"}
                    and self._expr_is_clean_callable_storage_value(
                        stmt.initializer,
                        decl_type,
                        decl_abi,
                        clean_storage_names,
                        clean_callable_names,
                    )
                ):
                    clean_storage_names[stmt.name] = decl_abi.describe()
                else:
                    clean_storage_names.pop(stmt.name, None)
                if isinstance(self._canonical_type(decl_type), HirFuncType):
                    if self._expr_is_clean_callable_value(stmt.initializer, clean_callable_names):
                        clean_callable_names.add(stmt.name)
                    else:
                        clean_callable_names.discard(stmt.name)
            elif isinstance(stmt, HirAssign):
                target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
                if target_name in clean_callable_names and not self._expr_is_clean_callable_value(stmt.value, clean_callable_names):
                    clean_callable_names.discard(target_name)
                if target_name in clean_storage_names:
                    target_abi = self._callable_storage_abi_for_clean_signature(getattr(stmt.target, "resolved_type", None))
                    target_desc = target_abi.describe() if target_abi is not None else clean_storage_names[target_name]
                    if not self._expr_is_clean_callable_storage_value(
                        stmt.value,
                        self._canonical_type(getattr(stmt.target, "resolved_type", None)),
                        target_abi,
                        clean_storage_names,
                        clean_callable_names,
                    ):
                        clean_storage_names.pop(target_name, None)
                    else:
                        clean_storage_names[target_name] = target_desc
            elif isinstance(stmt, HirReturn) and stmt.value is not None:
                saw_return = True
                if not self._expr_is_clean_callable_storage_value(
                    stmt.value,
                    return_type,
                    expected,
                    clean_storage_names,
                    clean_callable_names,
                ):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _clean_callable_storage_param_names_by_abi(self, func: HirFunction | None) -> dict[str, str]:
        if not isinstance(func, HirFunction):
            return {}
        names: dict[str, str] = {}
        for param in getattr(func, "params", []):
            typ = self._canonical_type(param.type_annotation or getattr(param, "resolved_type", None))
            abi = self._callable_storage_abi_for_clean_signature(typ)
            if abi is not None and getattr(abi, "kind", None) not in {"callable", "ref"}:
                names[param.name] = abi.describe()
        return names

    def _expr_is_clean_callable_storage_value(
        self,
        expr: HirExpression | None,
        typ: HirType,
        expected,
        clean_storage_names: dict[str, str],
        clean_callable_names: set[str] | None = None,
    ) -> bool:
        if expected is None:
            return False
        if isinstance(expr, HirNameRef):
            return clean_storage_names.get(expr.name) == expected.describe()
        if isinstance(expr, HirCall):
            return self._call_returns_clean_callable_storage_matching(expr, expected)
        return self._expr_matches_clean_callable_storage(
            expr,
            typ,
            expected,
            clean_callable_names,
        )

    def _call_returns_clean_callable_storage_matching(self, expr: HirCall, expected) -> bool:
        if expected is None or self._call_has_runtime_kwargs_unpack(expr):
            return False
        if self._vref_dynamic_call_can_use_clean_abi(expr):
            result_abi = self._callable_storage_abi_for_clean_signature(
                getattr(expr, "resolved_type", None)
            )
            if result_abi is not None and result_abi.describe() == expected.describe():
                return True
        targets = self._clean_callable_storage_return_targets(expr)
        return bool(targets) and all(
            self._function_returns_clean_callable_storage_value(target)
            and (
                (target_abi := self._callable_storage_abi_for_clean_signature(getattr(target, "return_type", None)))
                is not None
            )
            and target_abi.describe() == expected.describe()
            for target in targets
        )

    def _clean_callable_storage_return_targets(self, expr: HirCall) -> list[HirFunction]:
        vref_targets = self._vref_dynamic_call_actual_methods(expr)
        if vref_targets:
            return vref_targets
        return self._call_target_functions(expr)

    def _function_returns_clean_ref_callable_storage_value(self, func: HirFunction) -> bool:
        return_type = self._canonical_type(getattr(func, "return_type", None))
        if not isinstance(return_type, (HirRefType, HirCrefType)):
            return False
        if self._callable_storage_abi_for_clean_signature(return_type.inner) is None:
            return False
        clean_ref_names = self._clean_ref_callable_storage_param_names(func)
        saw_return = False
        for stmt in self._walk_reachable_statements(func.body):
            if isinstance(stmt, HirReturn):
                saw_return = True
                if not self._expr_is_clean_ref_callable_storage_value(stmt.value, clean_ref_names):
                    return False
        return self._clean_callable_return_layout_has_verified_exits(func, saw_return)

    def _clean_callable_return_layout_has_verified_exits(self, func: HirFunction, saw_return: bool) -> bool:
        return saw_return or not self._function_support_body_can_fallthrough(getattr(func, "body", []))

    def _clean_ref_callable_storage_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        names: set[str] = set()
        for param in getattr(func, "params", []):
            typ = self._canonical_type(param.type_annotation or getattr(param, "resolved_type", None))
            if (
                isinstance(typ, (HirRefType, HirCrefType))
                and self._callable_storage_abi_for_clean_signature(typ.inner) is not None
            ):
                names.add(param.name)
        return names

    def _expr_is_clean_ref_callable_storage_value(
        self,
        expr: HirExpression | None,
        clean_ref_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_ref_names or set())
        if isinstance(expr, HirAttr):
            attr_type = self._canonical_type(self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None))
            if (
                isinstance(attr_type, (HirRefType, HirCrefType))
                and self._callable_storage_abi_for_clean_signature(attr_type.inner) is not None
            ):
                return self._class_field_clean_callable_storage_abi(
                    self._class_hint_for_expr(expr.obj),
                    expr.name,
                    attr_type,
                ) is not None
        if isinstance(expr, HirCall):
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            vref_targets = self._vref_dynamic_call_actual_methods(expr)
            if vref_targets:
                return all(self._function_returns_clean_ref_callable_storage_value(target) for target in vref_targets)
            targets = self._call_target_functions(expr)
            return bool(targets) and all(self._function_returns_clean_ref_callable_storage_value(target) for target in targets)
        if isinstance(expr, (HirRefExpr, HirCrefExpr)):
            ref_type = self._canonical_type(getattr(expr, "resolved_type", None))
            if not isinstance(ref_type, (HirRefType, HirCrefType)):
                return False
            inner_abi = self._callable_storage_abi_for_clean_signature(ref_type.inner)
            if inner_abi is None:
                return False
            return self._expr_matches_clean_callable_storage(expr.target, ref_type.inner, inner_abi, None)
        return False

    def _expr_is_clean_callable_value(self, expr: HirExpression | None, clean_locals: set[str] | None = None) -> bool:
        if expr is None:
            return False
        if self._expr_is_clean_ref_callable_deref(expr):
            return True
        if isinstance(expr, HirCrefLoadExpr):
            result_type = self._canonical_type(getattr(expr, "resolved_type", None))
            return (
                isinstance(result_type, HirFuncType)
                and self._expr_is_clean_ref_callable_storage_source(expr.source)
            )
        target = getattr(expr, "_function_value_target", None)
        if self._callable_target_can_use_clean_abi(target):
            return True
        if isinstance(expr, HirNameRef):
            if clean_locals is not None and expr.name in clean_locals:
                return True
            target = expr.resolved_def if isinstance(expr.resolved_def, HirFunction) else None
            if self._callable_target_can_use_clean_abi(target):
                return True
            if isinstance(expr.resolved_def, HirVarDecl):
                target = getattr(expr.resolved_def, "_function_alias", None)
                return self._callable_target_can_use_clean_abi(target)
        if isinstance(expr, HirAttr):
            return self._class_field_uses_clean_callable_storage(
                self._class_hint_for_expr(expr.obj),
                expr.name,
                self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None),
            )
        if isinstance(expr, HirCall):
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            if (
                isinstance(self._canonical_type(getattr(expr, "resolved_type", None)), HirFuncType)
                and self._vref_dynamic_call_can_use_clean_abi(expr)
            ):
                return True
            targets = self._call_target_functions(expr)
            return bool(targets) and all(self._function_returns_clean_callable_value(resolved) for resolved in targets)
        return False

    def _expr_is_clean_ref_callable_deref(self, expr: HirExpression | None) -> bool:
        if not isinstance(expr, HirCall):
            return False
        if expr.args or expr.kwargs or self._call_has_runtime_kwargs_unpack(expr):
            return False
        callee = getattr(expr, "callee", None)
        if not self._expr_is_clean_ref_callable_storage_source(callee):
            return False
        canonical_type = getattr(self, "_canonical_type", lambda typ: typ)
        callee_type = canonical_type(getattr(callee, "resolved_type", None))
        result_type = canonical_type(getattr(expr, "resolved_type", None))
        return (
            isinstance(callee_type, (HirRefType, HirCrefType))
            and isinstance(canonical_type(callee_type.inner), HirFuncType)
            and isinstance(result_type, HirFuncType)
        )

    def _expr_is_clean_ref_callable_tuple_deref(self, expr: HirExpression | None) -> bool:
        if not isinstance(expr, HirCall):
            return False
        if expr.args or expr.kwargs or self._call_has_runtime_kwargs_unpack(expr):
            return False
        callee = getattr(expr, "callee", None)
        if not self._expr_is_clean_ref_callable_storage_source(callee):
            return False
        canonical_type = getattr(self, "_canonical_type", lambda typ: typ)
        callee_type = canonical_type(getattr(callee, "resolved_type", None))
        result_type = canonical_type(getattr(expr, "resolved_type", None))
        return (
            isinstance(callee_type, (HirRefType, HirCrefType))
            and isinstance(canonical_type(callee_type.inner), HirTupleType)
            and isinstance(result_type, HirTupleType)
            and self._type_is_top_level_callable_tuple(result_type)
        )

    def _expr_is_clean_ref_callable_storage_deref(
        self,
        expr: HirExpression | None,
        expected_kind: str | None = None,
    ) -> bool:
        if not isinstance(expr, HirCall):
            return False
        if expr.args or expr.kwargs or self._call_has_runtime_kwargs_unpack(expr):
            return False
        callee = getattr(expr, "callee", None)
        if not self._expr_is_clean_ref_callable_storage_source(callee):
            return False
        canonical_type = getattr(self, "_canonical_type", lambda typ: typ)
        storage_abi_for_type = getattr(self, "_callable_storage_abi_for_clean_signature", lambda typ: None)
        callee_type = canonical_type(getattr(callee, "resolved_type", None))
        result_type = canonical_type(getattr(expr, "resolved_type", None))
        if not isinstance(callee_type, (HirRefType, HirCrefType)):
            return False
        callee_inner_abi = storage_abi_for_type(callee_type.inner)
        result_abi = storage_abi_for_type(result_type)
        if callee_inner_abi is None or result_abi is None:
            return False
        if expected_kind is not None and getattr(result_abi, "kind", None) != expected_kind:
            return False
        return callee_inner_abi.describe() == result_abi.describe()

    def _expr_is_clean_ref_callable_storage_source(self, expr: HirExpression | None) -> bool:
        if isinstance(expr, HirNameRef):
            return True
        if isinstance(expr, HirSubscript):
            canonical_type = getattr(self, "_canonical_type", lambda typ: typ)
            result_type = canonical_type(getattr(expr, "resolved_type", None))
            obj_type = canonical_type(getattr(expr.obj, "resolved_type", None))
            storage_abi_for_type = getattr(self, "_callable_storage_abi_for_clean_signature", lambda typ: None)
            storage_abi = storage_abi_for_type(obj_type)
            if isinstance(obj_type, HirListType):
                child_abi = self._list_element_callable_storage_abi(None, storage_abi)
            elif isinstance(obj_type, HirDictType):
                child_abi = self._dict_value_callable_storage_abi(None, storage_abi)
            elif isinstance(obj_type, HirTupleType):
                child_abi = self._tuple_static_subscript_callable_storage_child_abi(expr, storage_abi)
            else:
                child_abi = None
            result_inner_storage_abi = (
                storage_abi_for_type(result_type.inner)
                if isinstance(result_type, (HirRefType, HirCrefType))
                else None
            )
            ref_child_is_clean = (
                child_abi is not None
                and getattr(child_abi, "kind", None) == "ref"
                and result_inner_storage_abi is not None
                and (ref_child_abi := self._ref_inner_callable_storage_abi(None, child_abi)) is not None
                and ref_child_abi.has_clean_callable()
            )
            return (
                isinstance(result_type, (HirRefType, HirCrefType))
                and ref_child_is_clean
            )
        if not isinstance(expr, HirCall):
            return False
        if self._call_has_runtime_kwargs_unpack(expr):
            return False
        canonical_type = getattr(self, "_canonical_type", lambda typ: typ)
        result_type = canonical_type(getattr(expr, "resolved_type", None))
        if not isinstance(result_type, (HirRefType, HirCrefType)):
            return False
        if (
            self._vref_dynamic_call_can_use_clean_abi(expr)
            and self._callable_storage_abi_for_clean_signature(result_type.inner) is not None
        ):
            return True
        targets = self._call_target_functions(expr)
        if not targets:
            targets = self._vref_dynamic_call_actual_methods(expr)
        if not targets:
            return False
        return all(self._function_returns_clean_ref_callable_storage_value(target) for target in targets)

    def _tuple_static_subscript_callable_storage_child_abi(self, expr: HirSubscript, storage_abi):
        if storage_abi is None or getattr(storage_abi, "kind", None) != "tuple":
            return None
        index_expr = getattr(expr, "index", None)
        if not isinstance(index_expr, HirLiteral) or getattr(index_expr, "kind", None) != "int":
            return None
        index = getattr(index_expr, "value", None)
        if not isinstance(index, int):
            return None
        return self._tuple_child_callable_storage_abi(storage_abi, index)

    def _expr_is_legacy_callable_boundary_source(self, expr: HirExpression | None) -> bool:
        if not isinstance(expr, HirCall):
            return False
        if self._call_has_runtime_kwargs_unpack(expr):
            return False
        result_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if not isinstance(result_type, HirFuncType):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        return not all(self._function_returns_clean_callable_value(resolved) for resolved in targets)

    def _expr_is_clean_callable_value_or_storage_element(
        self,
        expr: HirExpression | None,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
    ) -> bool:
        return (
            self._expr_is_clean_callable_value(expr, clean_callable_names)
            or self._expr_is_clean_callable_list_element(
                expr,
                clean_callable_list_names,
                clean_dict_names=clean_callable_dict_names,
                clean_tuple_names=clean_callable_tuple_names,
            )
            or self._expr_is_clean_callable_dict_element(
                expr,
                clean_callable_dict_names,
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
            )
            or self._expr_is_clean_callable_tuple_element(
                expr,
                clean_callable_tuple_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
            )
            or self._expr_is_clean_callable_array_element(expr, clean_callable_array_names)
        )

    def _list_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._type_is_top_level_callable_list(typ):
            return False
        return self._expr_is_clean_callable_list_value(
            stmt.initializer,
            clean_locals,
            clean_list_names,
            clean_tuple_names,
            clean_dict_names,
        )

    def _dict_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._type_is_top_level_callable_dict_value(typ):
            return False
        return self._expr_is_clean_callable_dict_value(
            stmt.initializer,
            clean_locals,
            clean_dict_names,
            clean_tuple_names,
            clean_list_names,
        )

    def _set_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_set_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._type_is_top_level_callable_set(typ):
            return False
        return self._expr_is_clean_callable_set_value(stmt.initializer, clean_locals, clean_set_names)

    def _array_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_array_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._type_is_top_level_callable_array(typ):
            return False
        return self._expr_is_clean_callable_array_value(stmt.initializer, clean_locals, clean_array_names)

    def _tuple_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_locals: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._type_is_top_level_callable_tuple(typ):
            return False
        return self._expr_is_clean_callable_tuple_value(
            stmt.initializer,
            clean_locals,
            clean_tuple_names,
            clean_list_names=clean_list_names,
            clean_dict_names=clean_dict_names,
        )

    def _expr_is_clean_callable_list_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_list_names or set())
        if isinstance(expr, HirAttr):
            field_type = self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None)
            class_hint = self._class_hint_for_expr(expr.obj)
            return (
                self._class_field_clean_callable_storage_abi_kind(
                    class_hint,
                    expr.name,
                    field_type,
                    "list",
                )
                or self._class_field_clean_callable_list_elem_abi(
                    class_hint,
                    expr.name,
                    field_type,
                ) is not None
                or self._class_field_clean_callable_list_tuple_abis(
                    class_hint,
                    expr.name,
                    field_type,
                ) is not None
                or self._class_field_clean_callable_list_list_elem_abi(
                    class_hint,
                    expr.name,
                    field_type,
                ) is not None
            )
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, "list"):
                return True
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            list_type = self._canonical_type(getattr(expr, "resolved_type", None))
            expected = self._callable_storage_abi_for_clean_signature(list_type)
            if (
                expected is not None
                and getattr(expected, "kind", None) == "list"
                and self._call_returns_clean_callable_storage_matching(expr, expected)
            ):
                return True
            targets = self._call_target_functions(expr)
            return bool(targets) and all(self._function_returns_clean_callable_list_value(resolved) for resolved in targets)
        # 第一步：容器访问沿来源 storage 递归证明，区分切片与元素读取。
        if isinstance(expr, HirSubscript):
            return self._expr_is_clean_callable_list_subscript(
                expr,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )

        # 第二步：拼接同时证明左右值；literal 按元素 storage 形态逐层证明。
        if isinstance(expr, HirBinOp) and expr.op == "+":
            return self._expr_is_clean_callable_list_concat(
                expr,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if not isinstance(expr, HirListLiteral):
            return False
        return self._expr_is_clean_callable_list_literal(
            expr,
            clean_locals,
            clean_list_names,
            clean_tuple_names,
            clean_dict_names,
        )

    def _expr_is_clean_callable_list_subscript(
        self,
        expr: HirSubscript,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """证明 list subscript 结果继承来源值的 clean callable storage。"""

        result_type = self._canonical_type(getattr(expr, "resolved_type", None))
        obj_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        if (
            isinstance(result_type, HirListType)
            and isinstance(obj_type, HirListType)
            and self._list_elem_list_elem_callable_abi_for_clean_signature(obj_type) == "clean"
            and self._type_is_top_level_callable_list(result_type)
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if (
            isinstance(result_type, HirListType)
            and isinstance(obj_type, HirListType)
            and self._list_elem_tuple_callable_abis_for_clean_signature(obj_type) is not None
            and (
                self._list_elem_tuple_callable_abis_for_clean_signature(result_type) is not None
                or self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(result_type) is not None
                or self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(result_type) is not None
            )
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if (
            isinstance(result_type, HirListType)
            and isinstance(obj_type, HirTupleType)
            and isinstance(self._canonical_type(result_type.inner), HirFuncType)
            and self._tuple_type_list_elem_callable_abis_for_clean_signature(obj_type) is not None
        ):
            return self._expr_is_clean_callable_tuple_value(
                expr.obj,
                clean_locals,
                clean_tuple_names,
                clean_list_names=clean_list_names,
                clean_dict_names=clean_dict_names,
            )
        if (
            isinstance(result_type, HirListType)
            and isinstance(obj_type, HirDictType)
            and self._dict_value_list_elem_callable_abi_for_clean_signature(obj_type) == "clean"
            and self._type_is_top_level_callable_list(result_type)
        ):
            return self._expr_is_clean_callable_dict_value(
                expr.obj,
                clean_locals,
                clean_dict_names=clean_dict_names,
                clean_tuple_names=clean_tuple_names,
            )
        if (
            isinstance(result_type, HirListType)
            and isinstance(obj_type, HirDictType)
            and self._dict_value_tuple_callable_abis_for_clean_signature(obj_type) is not None
            and self._list_elem_tuple_callable_abis_for_clean_signature(result_type) is not None
        ):
            return self._expr_is_clean_callable_dict_value(
                expr.obj,
                clean_locals,
                clean_dict_names=clean_dict_names,
                clean_tuple_names=clean_tuple_names,
            )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirListType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and self._list_elem_dict_value_callable_abi_for_clean_signature(obj_type) is not None
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirListType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and self._list_elem_dict_tuple_callable_abis_for_clean_signature(obj_type) is not None
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirListType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and (
                self._list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(obj_type) is not None
                or self._list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(obj_type) is not None
                or self._list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(obj_type) is not None
            )
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if (
            not isinstance(obj_type, HirListType)
            or (
                not isinstance(self._canonical_type(obj_type.inner), HirFuncType)
                and self._list_elem_list_elem_callable_abi_for_clean_signature(obj_type) is None
                and self._list_elem_tuple_callable_abis_for_clean_signature(obj_type) is None
                and self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(obj_type) is None
                and self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(obj_type) is None
                and self._list_elem_dict_value_callable_abi_for_clean_signature(obj_type) is None
                and self._list_elem_dict_tuple_callable_abis_for_clean_signature(obj_type) is None
                and self._list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(obj_type) is None
                and self._list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(obj_type) is None
                and self._list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(obj_type) is None
            )
        ):
            return False
        is_slice = isinstance(expr.index, HirSlice) or bool(getattr(expr, "_slice_value_subscript", False))
        return (
            is_slice
            and isinstance(expr.obj, HirNameRef)
            and expr.obj.name in (clean_list_names or set())
        )

    def _expr_is_clean_callable_list_concat(
        self,
        expr: HirBinOp,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """证明 list 拼接的两侧都满足同一 clean callable storage 约束。"""

        result_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if (
            not isinstance(result_type, HirListType)
            or (
                not isinstance(self._canonical_type(result_type.inner), HirFuncType)
                and self._list_elem_list_elem_callable_abi_for_clean_signature(result_type) is None
                and self._list_elem_tuple_callable_abis_for_clean_signature(result_type) is None
                and self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(result_type) is None
                and self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(result_type) is None
            )
        ):
            return False
        return (
            self._expr_is_clean_callable_list_value(
                expr.left,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
            and self._expr_is_clean_callable_list_value(
                expr.right,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        )

    def _expr_is_clean_callable_list_literal(
        self,
        expr: HirListLiteral,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """按元素的递归 storage 形态证明 list literal 的 callable ABI。"""

        list_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if not isinstance(list_type, HirListType):
            return False
        if not expr.elements:
            return True
        expected_storage_abi = self._callable_storage_abi_for_clean_signature(list_type)
        if (
            expected_storage_abi is not None
            and getattr(expected_storage_abi, "kind", None) == "list"
            and self._expr_matches_clean_callable_storage(
                expr,
                list_type,
                expected_storage_abi,
                clean_locals,
            )
        ):
            return True
        if isinstance(self._canonical_type(list_type.inner), HirFuncType):
            return all(self._expr_is_clean_callable_value(element, clean_locals) for element in expr.elements)
        if self._list_elem_list_elem_callable_abi_for_clean_signature(list_type) == "clean":
            return all(
                self._expr_is_clean_callable_list_value(
                    element,
                    clean_locals,
                    clean_list_names,
                    clean_tuple_names,
                    clean_dict_names,
                )
                for element in expr.elements
            )
        if self._list_elem_tuple_callable_abis_for_clean_signature(list_type) is not None:
            if isinstance(self._canonical_type(list_type.inner), HirListType):
                return all(
                    self._expr_is_clean_callable_list_value(
                        element,
                        clean_locals,
                        clean_list_names,
                        clean_tuple_names,
                        clean_dict_names,
                    )
                    for element in expr.elements
                )
            return all(
                self._expr_is_clean_callable_tuple_value(element, clean_locals, clean_tuple_names)
                for element in expr.elements
            )
        if self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(list_type) is not None:
            if isinstance(self._canonical_type(list_type.inner), HirListType):
                return all(
                    self._expr_is_clean_callable_list_value(
                        element,
                        clean_locals,
                        clean_list_names,
                        clean_tuple_names,
                        clean_dict_names,
                    )
                    for element in expr.elements
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    element,
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                )
                for element in expr.elements
            )
        if self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(list_type) is not None:
            if isinstance(self._canonical_type(list_type.inner), HirListType):
                return all(
                    self._expr_is_clean_callable_list_value(
                        element,
                        clean_locals,
                        clean_list_names,
                        clean_tuple_names,
                        clean_dict_names,
                    )
                    for element in expr.elements
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    element,
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                )
                for element in expr.elements
            )
        if self._list_elem_dict_value_callable_abi_for_clean_signature(list_type) is not None:
            return all(
                self._expr_is_clean_callable_dict_value(
                    element,
                    clean_locals,
                    clean_dict_names=clean_dict_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_list_names=clean_list_names,
                )
                for element in expr.elements
            )
        if self._list_elem_dict_tuple_callable_abis_for_clean_signature(list_type) is not None:
            return all(
                self._expr_is_clean_callable_dict_value(
                    element,
                    clean_locals,
                    clean_dict_names=clean_dict_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_list_names=clean_list_names,
                )
                for element in expr.elements
            )
        if (
            self._list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(list_type) is not None
            or self._list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(list_type) is not None
            or self._list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(list_type) is not None
        ):
            return all(
                self._expr_is_clean_callable_dict_value(
                    element,
                    clean_locals,
                    clean_dict_names=clean_dict_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_list_names=clean_list_names,
                )
                for element in expr.elements
            )
        return False

    def _expr_is_clean_callable_list_element(
        self,
        expr: HirExpression | None,
        clean_list_names: set[str] | None = None,
        *,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type(getattr(expr, "resolved_type", None)), HirFuncType):
            return False
        return self._expr_is_clean_callable_list_value(
            expr.obj,
            clean_list_names=clean_list_names,
            clean_dict_names=clean_dict_names,
            clean_tuple_names=clean_tuple_names,
        )

    def _expr_is_clean_callable_dict_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_list_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_dict_names or set())
        # 容器元素读取沿来源 storage 递归证明，避免在 dispatcher 内混合类型组合。
        if isinstance(expr, HirSubscript):
            return self._expr_is_clean_callable_dict_subscript(
                expr,
                clean_locals,
                clean_dict_names,
                clean_tuple_names,
                clean_list_names,
            )
        if isinstance(expr, HirAttr):
            field_type = self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None)
            class_hint = self._class_hint_for_expr(expr.obj)
            return (
                self._class_field_clean_callable_storage_abi_kind(
                    class_hint,
                    expr.name,
                    field_type,
                    "dict_value",
                )
                or self._class_field_clean_callable_dict_value_abi(
                    class_hint,
                    expr.name,
                    field_type,
                ) is not None
                or self._class_field_clean_callable_dict_list_elem_abi(
                    class_hint,
                    expr.name,
                    field_type,
                ) is not None
                or self._class_field_clean_callable_dict_tuple_abis(
                    class_hint,
                    expr.name,
                    field_type,
                ) is not None
            )
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, "dict_value"):
                return True
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            dict_type = self._canonical_type(getattr(expr, "resolved_type", None))
            expected = self._callable_storage_abi_for_clean_signature(dict_type)
            if (
                expected is not None
                and getattr(expected, "kind", None) == "dict_value"
                and self._call_returns_clean_callable_storage_matching(expr, expected)
            ):
                return True
            targets = self._call_target_functions(expr)
            return bool(targets) and all(self._function_returns_clean_callable_dict_value(resolved) for resolved in targets)
        if not isinstance(expr, HirDictLiteral):
            return False
        return self._expr_is_clean_callable_dict_literal(
            expr,
            clean_locals,
            clean_dict_names,
            clean_tuple_names,
            clean_list_names,
        )

    def _expr_is_clean_callable_dict_subscript(
        self,
        expr: HirSubscript,
        clean_locals: set[str] | None,
        clean_dict_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
    ) -> bool:
        """证明 dict subscript 结果继承来源容器的 clean callable storage。"""

        result_type = self._canonical_type(getattr(expr, "resolved_type", None))
        obj_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirDictType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and self._type_is_top_level_callable_dict_value(obj_type)
        ):
            return self._expr_is_clean_callable_dict_value(
                expr.obj,
                clean_locals,
                clean_dict_names=clean_dict_names,
                clean_tuple_names=clean_tuple_names,
                clean_list_names=clean_list_names,
            )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirListType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and (
                self._list_elem_dict_value_callable_abi_for_clean_signature(obj_type) is not None
                or self._list_elem_dict_tuple_callable_abis_for_clean_signature(obj_type) is not None
                or self._list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(obj_type) is not None
            )
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names=clean_list_names,
                clean_tuple_names=clean_tuple_names,
                clean_dict_names=clean_dict_names,
            )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirTupleType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and self._tuple_type_dict_value_callable_abis_for_clean_signature(obj_type) is not None
        ):
            return self._expr_is_clean_callable_tuple_value(
                expr.obj,
                clean_locals,
                clean_tuple_names,
                clean_list_names=clean_list_names,
                clean_dict_names=clean_dict_names,
            )
        return False

    def _expr_is_clean_callable_dict_literal(
        self,
        expr: HirDictLiteral,
        clean_locals: set[str] | None,
        clean_dict_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
    ) -> bool:
        """按 value 的递归 storage 形态证明 dict literal 的 callable ABI。"""

        dict_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if not isinstance(dict_type, HirDictType):
            return False
        expected_storage_abi = self._callable_storage_abi_for_clean_signature(dict_type)
        if (
            expected_storage_abi is not None
            and getattr(expected_storage_abi, "kind", None) == "dict_value"
            and self._expr_matches_clean_callable_storage(
                expr,
                dict_type,
                expected_storage_abi,
                clean_locals,
            )
        ):
            return True
        if self._dict_value_callable_abi_for_clean_signature(dict_type) == "clean":
            return all(self._expr_is_clean_callable_value(value, clean_locals) for _, value in expr.entries)
        if self._dict_value_list_elem_callable_abi_for_clean_signature(dict_type) == "clean":
            value_type = self._canonical_type(dict_type.value)
            if isinstance(value_type, HirDictType):
                return all(
                    self._expr_is_clean_callable_dict_value(
                        value,
                        clean_locals,
                        clean_dict_names=clean_dict_names,
                        clean_tuple_names=clean_tuple_names,
                        clean_list_names=clean_list_names,
                    )
                    for _, value in expr.entries
                )
            return all(
                self._expr_is_clean_callable_list_value(
                    value,
                    clean_locals,
                    clean_list_names=clean_list_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_dict_names=clean_dict_names,
                )
                for _, value in expr.entries
            )
        if self._dict_value_tuple_callable_abis_for_clean_signature(dict_type) is not None:
            if isinstance(self._canonical_type(dict_type.value), HirListType):
                return all(
                    self._expr_is_clean_callable_list_value(
                        value,
                        clean_locals,
                        clean_list_names=clean_list_names,
                        clean_tuple_names=clean_tuple_names,
                    )
                    for _, value in expr.entries
                )
            return all(
                self._expr_is_clean_callable_tuple_value(value, clean_locals, clean_tuple_names)
                for _, value in expr.entries
            )
        if self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(dict_type) is not None:
            if isinstance(self._canonical_type(dict_type.value), HirListType):
                return all(
                    self._expr_is_clean_callable_list_value(
                        value,
                        clean_locals,
                        clean_list_names=clean_list_names,
                        clean_tuple_names=clean_tuple_names,
                    )
                    for _, value in expr.entries
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    value,
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                )
                for _, value in expr.entries
            )
        if self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(dict_type) is not None:
            if isinstance(self._canonical_type(dict_type.value), HirListType):
                return all(
                    self._expr_is_clean_callable_list_value(
                        value,
                        clean_locals,
                        clean_list_names=clean_list_names,
                        clean_tuple_names=clean_tuple_names,
                        clean_dict_names=clean_dict_names,
                    )
                    for _, value in expr.entries
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    value,
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                )
                for _, value in expr.entries
            )
        if self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(dict_type) is not None:
            if isinstance(self._canonical_type(dict_type.value), HirListType):
                return all(
                    self._expr_is_clean_callable_list_value(
                        value,
                        clean_locals,
                        clean_list_names=clean_list_names,
                        clean_tuple_names=clean_tuple_names,
                        clean_dict_names=clean_dict_names,
                    )
                    for _, value in expr.entries
                )
            return all(
                self._expr_is_clean_callable_tuple_value(
                    value,
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                )
                for _, value in expr.entries
            )
        return False

    def _expr_is_clean_callable_dict_element(
        self,
        expr: HirExpression | None,
        clean_dict_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type(getattr(expr, "resolved_type", None)), HirFuncType):
            return False
        return self._expr_is_clean_callable_dict_value(
            expr.obj,
            clean_dict_names=clean_dict_names,
            clean_tuple_names=clean_tuple_names,
            clean_list_names=clean_list_names,
        )

    def _expr_is_clean_callable_tuple_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_tuple_names or set())
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, "tuple"):
                return True
            if self._expr_is_clean_ref_callable_tuple_deref(expr):
                return True
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            tuple_type = self._canonical_type(getattr(expr, "resolved_type", None))
            expected = self._callable_storage_abi_for_clean_signature(tuple_type)
            if (
                expected is not None
                and getattr(expected, "kind", None) == "tuple"
                and self._call_returns_clean_callable_storage_matching(expr, expected)
            ):
                return True
            targets = self._call_target_functions(expr)
            return bool(targets) and all(self._function_returns_clean_callable_tuple_value(resolved) for resolved in targets)
        if isinstance(expr, HirCrefLoadExpr):
            result_type = self._canonical_type(getattr(expr, "resolved_type", None))
            return (
                isinstance(result_type, HirTupleType)
                and self._type_is_top_level_callable_tuple(result_type)
                and self._expr_is_clean_ref_callable_storage_source(expr.source)
            )
        if isinstance(expr, HirAttr):
            field_type = self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None)
            class_hint = self._class_hint_for_expr(expr.obj)
            return (
                self._class_field_clean_callable_storage_abi_kind(
                    class_hint,
                    expr.name,
                    field_type,
                    "tuple",
                )
                or self._class_field_uses_clean_callable_tuple_storage(
                    class_hint,
                    expr.name,
                    field_type,
                )
            )
        # 第一步：subscript 先证明来源容器，再确认结果 tuple 的递归 storage 形态。
        if isinstance(expr, HirSubscript):
            return self._expr_is_clean_callable_tuple_subscript(
                expr,
                clean_locals,
                clean_tuple_names,
                clean_list_names,
                clean_dict_names,
            )

        # 第二步：literal 按声明的 element type 顺序验证每个实际元素。
        if not isinstance(expr, HirTupleLiteral):
            return False
        return self._expr_is_clean_callable_tuple_literal(
            expr,
            clean_locals,
            clean_tuple_names,
            clean_list_names,
            clean_dict_names,
        )

    def _expr_is_clean_callable_tuple_subscript(
        self,
        expr: HirSubscript,
        clean_locals: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """证明 tuple subscript 结果继承来源容器的 clean callable storage。"""

        result_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if (
            self._tuple_type_callable_abis_for_clean_signature(result_type) is None
            and self._tuple_type_list_elem_callable_abis_for_clean_signature(result_type) is None
            and self._tuple_type_tuple_elem_callable_abis_for_clean_signature(result_type) is None
            and self._tuple_type_dict_value_callable_abis_for_clean_signature(result_type) is None
        ):
            return False
        obj_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        if (
            isinstance(obj_type, HirListType)
            and (
                self._list_elem_tuple_callable_abis_for_clean_signature(obj_type) is not None
                or self._list_elem_tuple_list_elem_callable_abis_for_clean_signature(obj_type) is not None
                or self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(obj_type) is not None
                or self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(obj_type) is not None
            )
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_list_names=clean_list_names,
                clean_tuple_names=clean_tuple_names,
                clean_dict_names=clean_dict_names,
            )
        if (
            isinstance(obj_type, HirTupleType)
            and isinstance(result_type, HirTupleType)
            and self._tuple_type_tuple_elem_callable_abis_for_clean_signature(obj_type) is not None
            and self._type_is_top_level_callable_tuple(result_type)
        ):
            return self._expr_is_clean_callable_tuple_value(
                expr.obj,
                clean_locals,
                clean_tuple_names,
                clean_list_names=clean_list_names,
                clean_dict_names=clean_dict_names,
            )
        if (
            isinstance(obj_type, HirDictType)
            and (
                self._dict_value_tuple_callable_abis_for_clean_signature(obj_type) is not None
                or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(obj_type) is not None
                or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(obj_type) is not None
                or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(obj_type) is not None
            )
        ):
            return self._expr_is_clean_callable_dict_value(
                expr.obj,
                clean_dict_names=clean_dict_names,
                clean_tuple_names=clean_tuple_names,
                clean_list_names=clean_list_names,
            )
        return False

    def _expr_is_clean_callable_tuple_literal(
        self,
        expr: HirTupleLiteral,
        clean_locals: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_list_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """按声明顺序证明 tuple literal 各元素的 callable storage ABI。"""

        tuple_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if not isinstance(tuple_type, HirTupleType):
            return False
        expected_storage_abi = self._callable_storage_abi_for_clean_signature(tuple_type)
        if (
            expected_storage_abi is not None
            and getattr(expected_storage_abi, "kind", None) == "tuple"
            and self._expr_matches_clean_callable_storage(
                expr,
                tuple_type,
                expected_storage_abi,
                clean_locals,
            )
        ):
            return True
        for index, element_type in enumerate(tuple_type.elements):
            element_type = self._canonical_type(element_type)
            if isinstance(element_type, HirFuncType):
                if index >= len(expr.elements) or not self._expr_is_clean_callable_value(expr.elements[index], clean_locals):
                    return False
                continue
            if (
                isinstance(element_type, HirListType)
                and isinstance(self._canonical_type(element_type.inner), HirFuncType)
            ):
                if index >= len(expr.elements) or not self._expr_is_clean_callable_list_value(
                    expr.elements[index],
                    clean_locals,
                    clean_tuple_names=clean_tuple_names,
                ):
                    return False
                continue
            if (
                isinstance(element_type, HirTupleType)
                and self._tuple_type_callable_abis_for_clean_signature(element_type) is not None
            ):
                if index >= len(expr.elements) or not self._expr_is_clean_callable_tuple_value(
                    expr.elements[index],
                    clean_locals,
                    clean_tuple_names,
                    clean_list_names=clean_list_names,
                    clean_dict_names=clean_dict_names,
                ):
                    return False
                continue
            if (
                isinstance(element_type, HirDictType)
                and (
                    self._dict_value_callable_abi_for_clean_signature(element_type) == "clean"
                    or self._dict_value_list_elem_callable_abi_for_clean_signature(element_type) is not None
                    or self._dict_value_tuple_callable_abis_for_clean_signature(element_type) is not None
                    or self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(element_type) is not None
                    or self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(element_type) is not None
                    or self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(element_type) is not None
                )
            ):
                if index >= len(expr.elements) or not self._expr_is_clean_callable_dict_value(
                    expr.elements[index],
                    clean_locals,
                    clean_dict_names=clean_dict_names,
                    clean_tuple_names=clean_tuple_names,
                    clean_list_names=clean_list_names,
                ):
                    return False
        return True

    def _expr_is_clean_callable_array_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_array_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_array_names or set())
        array_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if not isinstance(array_type, HirArrayType):
            return False
        expected = self._callable_storage_abi_for_clean_signature(array_type)
        if expected is None or getattr(expected, "kind", None) != "array":
            return False
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, "array"):
                return True
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            return self._call_returns_clean_callable_storage_matching(expr, expected)
        if isinstance(expr, HirArrayConsExpr):
            child = self._array_element_callable_storage_abi(None, expected)
            return all(
                self._expr_matches_clean_callable_storage(element, array_type.inner, child, clean_locals)
                for element in expr.elements
            )
        if isinstance(expr, HirAttr):
            field_abi = self._class_field_clean_callable_storage_abi(
                self._class_hint_for_expr(expr.obj),
                expr.name,
                array_type,
            )
            return field_abi is not None and field_abi.describe() == expected.describe()
        return False

    def _expr_is_clean_callable_set_value(
        self,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_set_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_set_names or set())
        if isinstance(expr, HirAttr):
            field_type = self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None)
            return self._class_field_clean_callable_storage_abi_kind(
                self._class_hint_for_expr(expr.obj),
                expr.name,
                field_type,
                "set",
            )
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, "set"):
                return True
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            targets = self._call_target_functions(expr)
            return bool(targets) and all(self._function_returns_clean_callable_set_value(resolved) for resolved in targets)
        if not isinstance(expr, HirSetLiteral):
            return False
        set_type = self._canonical_type(getattr(expr, "resolved_type", None))
        expected = self._callable_storage_abi_for_clean_signature(set_type)
        if expected is None or getattr(expected, "kind", None) != "set":
            return False
        if self._set_elem_callable_abi_for_clean_signature(set_type) == "clean":
            return all(self._expr_is_clean_callable_value(element, clean_locals) for element in expr.elements)
        return self._set_literal_matches_clean_callable_storage(expr, set_type, clean_locals)

    def _set_literal_matches_clean_callable_storage(
        self,
        expr: HirSetLiteral,
        set_type: HirType,
        clean_locals: set[str] | None = None,
    ) -> bool:
        set_type = self._canonical_type(set_type)
        if not isinstance(set_type, HirSetType):
            return False
        expected_child = self._callable_storage_abi_for_clean_signature(set_type.inner)
        if expected_child is None:
            return False
        return all(
            self._expr_matches_clean_callable_storage(element, set_type.inner, expected_child, clean_locals)
            for element in expr.elements
        )

    def _expr_matches_clean_callable_storage(
        self,
        expr: HirExpression | None,
        typ: HirType,
        expected,
        clean_locals: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(typ)
        if expected is None:
            return True
        if expected.kind == "callable":
            return self._expr_is_clean_callable_value(expr, clean_locals)
        if isinstance(expr, HirAttr):
            attr_type = self._canonical_type(
                self._class_field_type_for_attr(expr) or getattr(expr, "resolved_type", None)
            )
            if repr(attr_type) != repr(typ):
                return False
            field_abi = self._class_field_clean_callable_storage_abi(
                self._class_hint_for_expr(expr.obj),
                expr.name,
                attr_type,
            )
            return field_abi is not None and field_abi.describe() == expected.describe()
        if isinstance(expr, HirNameRef):
            return False
        if isinstance(expr, HirCall):
            if (
                expected.kind == "array"
                and isinstance(typ, HirArrayType)
                and self._expr_is_clean_ref_callable_storage_deref(expr, "array")
            ):
                return True
            return self._call_returns_clean_callable_storage_matching(expr, expected)
        if expected.kind == "ref" and isinstance(typ, (HirRefType, HirCrefType)) and isinstance(expr, (HirRefExpr, HirCrefExpr)):
            child = self._ref_inner_callable_storage_abi(None, expected)
            return self._expr_matches_clean_callable_storage(expr.target, typ.inner, child, clean_locals)
        if expected.kind == "tuple" and isinstance(typ, HirTupleType) and isinstance(expr, HirTupleLiteral):
            for index, child in enumerate(self._tuple_child_callable_storage_abis(expected)):
                if child is None:
                    continue
                if index >= len(expr.elements):
                    return False
                if not self._expr_matches_clean_callable_storage(
                    expr.elements[index],
                    typ.elements[index],
                    child,
                    clean_locals,
                ):
                    return False
            return True
        if expected.kind == "list" and isinstance(typ, HirListType) and isinstance(expr, HirListLiteral):
            child = self._list_element_callable_storage_abi(None, expected)
            return all(self._expr_matches_clean_callable_storage(element, typ.inner, child, clean_locals) for element in expr.elements)
        if expected.kind == "dict_value" and isinstance(typ, HirDictType) and isinstance(expr, HirDictLiteral):
            child = self._dict_value_callable_storage_abi(None, expected)
            return all(self._expr_matches_clean_callable_storage(value, typ.value, child, clean_locals) for _key, value in expr.entries)
        if expected.kind == "set" and isinstance(typ, HirSetType) and isinstance(expr, HirSetLiteral):
            child = self._set_element_callable_storage_abi(None, expected)
            return all(self._expr_matches_clean_callable_storage(element, typ.inner, child, clean_locals) for element in expr.elements)
        if expected.kind == "array" and isinstance(typ, HirArrayType) and isinstance(expr, HirArrayConsExpr):
            child = self._array_element_callable_storage_abi(None, expected)
            return all(self._expr_matches_clean_callable_storage(element, typ.inner, child, clean_locals) for element in expr.elements)
        if expected.kind == "variant" and is_variant_family_type(typ) and isinstance(expr, HirVariantConsExpr):
            index = getattr(expr, "selected_index", None)
            if index is None or index < 0 or index >= len(typ.members):
                return False
            if not self._callable_storage_has_child_coverage(expected, "variant", index + 1):
                return False
            child = self._variant_member_callable_storage_abi(expected, index)
            if child is None:
                return True
            return self._expr_matches_clean_callable_storage(expr.value, typ.members[index], child, clean_locals)
        return False

    def _expr_is_clean_callable_tuple_element(
        self,
        expr: HirExpression | None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type(getattr(expr, "resolved_type", None)), HirFuncType):
            return False
        return self._expr_is_clean_callable_tuple_value(
            expr.obj,
            clean_locals=None,
            clean_tuple_names=clean_tuple_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
        )

    def _expr_is_clean_callable_array_element(
        self,
        expr: HirExpression | None,
        clean_array_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type(getattr(expr, "resolved_type", None)), HirFuncType):
            return False
        return self._expr_is_clean_callable_array_value(
            expr.obj,
            clean_locals=None,
            clean_array_names=clean_array_names,
        )

    def _clean_callable_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if isinstance(decl.type_annotation or getattr(decl, "resolved_type", None), HirFuncType)
            and not (
                isinstance(decl, HirParam)
                and self._callable_param_has_later_legacy_redefinition(decl, func)
            )
        }

    def _legacy_callable_boundary_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        return {
            param.name
            for param in getattr(func, "params", [])
            if isinstance(param.type_annotation or getattr(param, "resolved_type", None), HirFuncType)
            and self._callable_param_has_later_legacy_redefinition(param, func)
        }

    def _type_has_top_level_callable_storage_kind(self, typ: HirType | None, kind: str) -> bool:
        abi = self._callable_storage_abi_for_clean_signature(typ)
        return abi is not None and getattr(abi, "kind", None) == kind

    def _type_has_clean_callable_storage(self, typ: HirType | None) -> bool:
        abi = self._callable_storage_abi_for_clean_signature(typ)
        return abi is not None and abi.has_clean_callable()

    def _type_is_top_level_callable_list(self, typ: HirType | None) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "list")

    def _type_is_top_level_callable_tuple(self, typ: HirType | None) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "tuple")

    def _type_is_top_level_callable_array(self, typ: HirType | None) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "array")

    def _type_is_top_level_vref_tuple(self, typ: HirType | None) -> bool:
        return self._type_is_vref_tuple(typ)

    def _type_is_vref_tuple(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirTupleType) and bool(typ.elements) and all(
            isinstance(self._canonical_type(element), HirVrefType)
            for element in typ.elements
        )

    def _type_is_top_level_vref_list(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return isinstance(typ, HirListType) and (
            isinstance(self._canonical_type(typ.inner), HirVrefType)
            or self._type_is_vref_tuple(typ.inner)
        )

    def _type_is_top_level_vref_dict_value(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return (
            isinstance(typ, HirDictType)
            and (
                isinstance(self._canonical_type(typ.value), HirVrefType)
                or self._type_is_vref_tuple(typ.value)
            )
            and not self._type_contains_explicit_dynamic_exception_abi(typ.key)
        )

    def _type_is_clean_vref_storage_container(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirListType):
            return self._type_contains_clean_vref_receiver_storage(typ.inner)
        if isinstance(typ, HirDictType):
            return (
                not self._type_contains_explicit_dynamic_exception_abi(typ.key)
                and self._type_contains_clean_vref_receiver_storage(typ.value)
            )
        return False

    def _type_is_top_level_callable_dict_value(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        return (
            isinstance(typ, HirDictType)
            and self._type_has_top_level_callable_storage_kind(typ, "dict_value")
            and not self._type_contains_explicit_dynamic_exception_abi(typ.key)
        )

    def _set_elem_callable_abi_for_clean_signature(self, typ: HirType | None) -> str | None:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirSetType) and isinstance(self._canonical_type(typ.inner), HirFuncType):
            return "clean"
        return None

    def _type_is_top_level_callable_set(self, typ: HirType | None) -> bool:
        return self._type_has_top_level_callable_storage_kind(typ, "set")

    def _clean_callable_list_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_list(decl.type_annotation or getattr(decl, "resolved_type", None))
        }

    def _clean_callable_dict_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_dict_value(decl.type_annotation or getattr(decl, "resolved_type", None))
        }

    def _clean_callable_set_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_set(decl.type_annotation or getattr(decl, "resolved_type", None))
        }

    def _clean_callable_tuple_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_tuple(decl.type_annotation or getattr(decl, "resolved_type", None))
        }

    def _clean_callable_array_param_names(self, func: HirFunction | None) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        return {
            decl.name
            for decl in [
                *getattr(func, "params", []),
                *(
                    captured
                    for captured in getattr(func, "captured_vars", [])
                    if id(captured) not in by_ref_ids
                ),
            ]
            if self._type_is_top_level_callable_array(decl.type_annotation or getattr(decl, "resolved_type", None))
        }

    def _direct_called_functions(self, func: HirFunction) -> list[HirFunction]:
        called: list[HirFunction] = []
        called_ids: set[int] = set()
        for stmt in self._walk_statements(func.body):
            for expr in self._stmt_expressions(stmt):
                for node in self._walk_expressions(expr):
                    if isinstance(node, HirNewExpr):
                        for ctor in (
                            getattr(node, "resolved_ctor", None),
                            getattr(node, "resolved_elem_ctor", None),
                        ):
                            if isinstance(ctor, HirFunction) and id(ctor) not in called_ids:
                                called_ids.add(id(ctor))
                                called.append(ctor)
                    if not isinstance(node, HirCall):
                        continue
                    for resolved in self._call_target_functions(node):
                        if isinstance(resolved, HirFunction) and id(resolved) not in called_ids:
                            called_ids.add(id(resolved))
                            called.append(resolved)
        return called

    def _is_varargs_template(self, func: HirFunction) -> bool:
        """Static *args calls are lowered through generated fixed-arity instances."""
        if getattr(func, "_varargs_instance", False):
            return False
        if getattr(func, "_varargs_template", False):
            return True
        return any(param.is_args for param in func.params)

    def _is_kwargs_template(self, func: HirFunction) -> bool:
        """Static **kwargs calls are lowered through generated fixed-key instances."""
        if getattr(func, "_kwargs_instance", False):
            return False
        if getattr(func, "_kwargs_template", False):
            return True
        return any(param.is_kwargs for param in func.params)

    def _is_generic_function_template(self, func: HirFunction) -> bool:
        """Generic function templates are lowered through monomorphized instances."""
        return bool(func.generic_params) and not getattr(func, "_monomorphized", False)

    def _is_union_param_template(self, func: HirFunction) -> bool:
        """Static union-constraint calls are lowered through concrete instances."""
        return (
            getattr(func, "_union_param_template", False)
            and not getattr(func, "_union_param_instance", False)
        )

    def _is_duck_param_template(self, func: HirFunction) -> bool:
        """Unannotated-parameter calls are lowered through concrete instances."""
        return (
            getattr(func, "_duck_param_template", False)
            and not getattr(func, "_duck_param_instance", False)
        )

    def _is_class_constraint_param_template(self, func: HirFunction) -> bool:
        """Class-constraint calls are lowered through concrete instances."""
        return (
            getattr(func, "_class_constraint_param_template", False)
            and not getattr(func, "_class_constraint_param_instance", False)
        )

    def _is_signature_only_interface(self, func: HirFunction) -> bool:
        """@interface + ... declarations describe ABI but define no function body."""
        return bool(getattr(func, "is_interface_abi", False) and getattr(func, "is_ellipsis_body", False))

    def _is_generic_class_template(self, cls: HirClass) -> bool:
        return bool(cls.generic_params) and not getattr(cls, "_generic_class_instance", False)

    def _is_class_member_alias(self, func: HirFunction) -> bool:
        if getattr(func, "_class_member_order", None) is not None:
            return True
        for cls in self._classes.values():
            for member in cls.members:
                if isinstance(member, HirFunction) and member is func:
                    return True
        return False

    def _lower_class(self, cls: HirClass, mir: MirModule):
        """Lower class methods as functions with mangled names."""
        for member in cls.members:
            if isinstance(member, HirFunction):
                lower_for_vref = self._lowered_function_name(member) in getattr(
                    self, "_runtime_vref_reachable_method_names", set()
                )
                if self._is_generic_function_template(member) and not lower_for_vref:
                    continue
                if self._is_kwargs_template(member) and not lower_for_vref:
                    continue
                if self._is_union_param_template(member) and not lower_for_vref:
                    continue
                if self._is_class_constraint_param_template(member) and not lower_for_vref:
                    continue
                if self._is_duck_param_template(member) and not lower_for_vref:
                    continue
                if self._is_signature_only_interface(member):
                    continue
                member.name = f"{cls.name}__{member.name}"
                mir_func = self._lower_method(member, cls)
                mir.functions.append(mir_func)

    def _lower_method(self, func: HirFunction, cls: HirClass) -> MirFunction:
        """Lower a method. First param (self) is a struct pointer with no alloca."""
        prev_exc_state = self._exc_state
        prev_origin_module = self._current_function_origin_module
        prev_hir_func = getattr(self, "_current_hir_func", None)
        prev_match_narrowing_stack = list(getattr(self, "_match_narrowing_stack", []))
        self._current_function_origin_module = getattr(func, "_origin_module_name", None)
        self._current_hir_func = func
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        self._match_narrowing_stack = []
        return_type = self._function_effective_return_type(func)
        mf = MirFunction(name=func.name, return_type=return_type)
        self._configure_function_return_callable_abi(mf, func, return_type)
        mf.is_method = True
        mf.binds_receiver = self._method_binds_receiver(func)
        self._configure_function_exception_abi_metadata(mf, func, is_method=True)
        self._configure_exception_lowering(mf)
        self._current_func = mf

        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry

        if mf.binds_receiver:
            self._append_method_self_param(func, cls.name)
            user_params = func.params[1:]
        else:
            user_params = func.params
        pending_params = self._append_user_param_vars(user_params)
        self._setup_function_exception_state(mf)
        self._materialize_param_slots(pending_params)
        self._preallocate_implicit_destructure_locals(func)

        field_init_tracking = (
            mf.binds_receiver
            and (func.source_name or func.name) == "__init__"
        )
        if field_init_tracking:
            self._constructor_initialized_fields_stack.append(set())
            self._push_constructor_cleanup_context(cls.name)
        try:
            if getattr(func, "is_ellipsis_body", False):
                self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
            else:
                for stmt in func.body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(stmt)
        finally:
            if field_init_tracking:
                self._constructor_cleanup_context_stack.pop()
                self._constructor_initialized_fields_stack.pop()

        if self._current_block.terminator is None:
            self._emit_function_exit_cleanups()

        self._terminate_open_function_block()
        self._configure_exception_lowering(mf)

        self._exc_state = prev_exc_state
        self._current_function_origin_module = prev_origin_module
        self._current_hir_func = prev_hir_func
        self._match_narrowing_stack = prev_match_narrowing_stack
        return mf

    def _push_constructor_cleanup_context(self, class_name: str) -> None:
        self_var = self._var_map.get("self")
        field_flags: dict[str, MirVar] = {}
        bool_type = HirPrimitiveType(kind=PrimitiveKind.BOOL)
        for field_name in self._class_fields.get(class_name, {}):
            flag = self._current_func.new_var(f"{field_name}_initialized")
            flag.type = bool_type
            field_flags[field_name] = flag
            self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=flag))
            self._current_block.instructions.append(MirInstr(
                opcode=Opcode.STORE,
                lhs=MirOperand(kind="const", value=False, type=bool_type),
                rhs=MirOperand(kind="var", value=flag),
            ))
        self._constructor_cleanup_context_stack.append({
            "class_name": class_name,
            "self_var": self_var,
            "field_flags": field_flags,
            "initialized_fields": set(),
        })

    def _lower_function(self, func: HirFunction) -> MirFunction:
        prev_grounding = self._grounding
        prev_exc_state = self._exc_state
        prev_origin_module = self._current_function_origin_module
        prev_hir_func = getattr(self, "_current_hir_func", None)
        prev_match_narrowing_stack = list(getattr(self, "_match_narrowing_stack", []))
        self._current_function_origin_module = getattr(func, "_origin_module_name", None)
        self._current_hir_func = func
        if func.name.startswith('print__va_'):
            self._grounding = grounding_for_module(func.name)
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        self._match_narrowing_stack = []
        return_type = self._function_effective_return_type(func)
        mf = MirFunction(name=func.name, return_type=return_type)
        self._configure_function_return_callable_abi(mf, func, return_type)
        self._configure_function_exception_abi_metadata(mf, func, is_method=False)
        self._configure_exception_lowering(mf)
        self._current_func = mf

        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry
        self._append_capture_params(func)

        pending_params = self._append_user_param_vars(func.params)
        self._setup_function_exception_state(mf)
        self._materialize_param_slots(pending_params)
        self._preallocate_implicit_destructure_locals(func)

        top_level_eh = self._build_zero_cost_main_uncaught_region() if (
            func.name == "main"
            and self._mir_function_uses_zero_cost_exception_abi(mf)
        ) else None
        if getattr(func, "is_ellipsis_body", False):
            self._current_block.terminator = MirInstr(opcode=Opcode.TRAP)
        elif top_level_eh is not None:
            with self._zero_cost_eh_region(top_level_eh):
                self._emit_module_lifecycle_call(MODULE_INIT_FUNCTION_NAME)
                for stmt in func.body:
                    if self._current_block.terminator is not None:
                        break
                    self._lower_stmt(stmt)
        else:
            if func.name == "main":
                self._emit_module_lifecycle_call(MODULE_INIT_FUNCTION_NAME)
            for stmt in func.body:
                if self._current_block.terminator is not None:
                    break
                self._lower_stmt(stmt)

        if self._current_block.terminator is None:
            self._emit_function_exit_cleanups()

        self._terminate_open_function_block()
        self._configure_exception_lowering(mf)
        self._grounding = prev_grounding
        self._exc_state = prev_exc_state
        self._current_function_origin_module = prev_origin_module
        self._current_hir_func = prev_hir_func
        self._match_narrowing_stack = prev_match_narrowing_stack
        return mf

    def _build_zero_cost_main_uncaught_region(self) -> MirEHRegion | None:
        if self._current_func is None:
            return None
        landing_block = self._current_func.new_block("main_uncaught_landing")
        trap_block = self._current_func.new_block("main_uncaught_trap")
        landing_pad = MirLandingPad(
            label=landing_block.label,
            cleanup=False,
            catches=[MirCatchClause(type_name=None, type_id=None, target_label=trap_block.label)],
        )
        sequence = build_catch_landing_sequence(
            self._current_func,
            landing_block,
            landing_pad=landing_pad,
            catches=(MirCatchClause(type_name=None, type_id=None, target_label=trap_block.label),),
            unmatched_label=trap_block.label,
            name_prefix="main_uncaught",
        )
        previous_block = self._current_block
        self._current_block = trap_block
        self._emit_exception_payload_dynamic_value_cleanup(sequence.payload, sequence.type_id)
        self._current_block.terminator = MirRethrowTerminator(
            caught_exception=sequence.caught_exception,
            unwind_label=None,
        )
        self._current_block = previous_block
        return MirEHRegion(
            name="main_uncaught",
            landing_pad=landing_pad,
        )

    def _setup_function_exception_state(self, mf: MirFunction) -> None:
        if self._mir_function_uses_zero_cost_exception_abi(mf):
            self._exc_state = None
            return
        if getattr(mf, "exception_lowering_mode", None) == ExceptionLoweringMode.LEGACY_STATE:
            raise TypeError(
                f"{mf.name}: legacy exception state shim has been removed; "
                "ordinary functions must use zero-cost exception lowering"
            )

        raise TypeError(f"unsupported exception lowering mode: {mf.exception_lowering_mode!r}")

    def _configure_exception_lowering(self, mf: MirFunction) -> None:
        if (
            self._mir_function_uses_zero_cost_exception_abi(mf)
            and getattr(mf, "landing_blocks", None)
        ):
            mf.personality = DEFAULT_EH_PERSONALITY

    def _configure_function_exception_abi_metadata(
        self,
        mf: MirFunction,
        func: HirFunction,
        *,
        is_method: bool,
    ) -> None:
        mf.exception_lowering_mode = ExceptionLoweringMode.ZERO_COST
        self._annotate_exception_abi_fallback_reason(mf, func)
        self._reject_unsupported_exception_abi_fallback(mf, func)

    def _annotate_exception_abi_fallback_reason(self, mf: MirFunction, func: HirFunction) -> None:
        if self._function_supports_zero_cost_fast_path(func):
            mf.explicit_exception_abi_reason = None
            return
        mf.explicit_exception_abi_reason = (
            self._function_explicit_exception_abi_reason(func)
            or "unsupported_zero_cost_boundary"
        )

    def _reject_unsupported_exception_abi_fallback(self, mf: MirFunction, func: HirFunction) -> None:
        reason = getattr(mf, "explicit_exception_abi_reason", None)
        if reason == "unsupported_catch_binding_payload_access":
            raise TypeError(
                f"{getattr(func, 'source_name', None) or func.name}: unsupported ExceptionRecord payload access; "
                "payload unsafe_cast from a catch-all binding requires a matching type guard "
                "or a unique user exception payload type"
            )
        if reason == "unsupported_user_exception_payload_ref_escape":
            raise TypeError(
                f"{getattr(func, 'source_name', None) or func.name}: unsupported user exception payload ref escape; "
                "an except-bound user exception ref is only valid inside the handler"
            )
        if (
            reason is not None
            and not self._legacy_exception_abi_reason_is_allowed_boundary(reason)
        ):
            raise TypeError(
                f"{getattr(func, 'source_name', None) or func.name}: unsupported zero-cost exception boundary "
                f"({reason or 'unknown'}); this function must use zero-cost exception lowering "
                "or be rejected at the boundary"
            )

    def _legacy_exception_abi_reason_is_allowed_boundary(self, reason: str | None) -> bool:
        return reason in ALLOWED_LEGACY_EXCEPTION_ABI_BOUNDARY_REASONS

    def _function_explicit_exception_abi_reason(self, func: HirFunction) -> str | None:
        lowered_name = self._lowered_function_name(func)
        if self._is_legacy_callable_storage_target_name(lowered_name):
            return "legacy_callable_storage_target"
        if getattr(func, "_builtin_module", None):
            return None
        if lowered_name in getattr(self, "_runtime_vref_method_names", set()):
            return "runtime_vref_method_boundary"
        owner_class_name = getattr(func, "_owner_class_name", None)
        if (
            owner_class_name is not None
            and self._method_binds_receiver(func)
            and not self._method_owner_supports_zero_cost_fast_path(func, owner_class_name)
        ):
            return "method_owner_storage_boundary"
        if (
            func.name == "main"
            and self._function_contains_try(func)
            and self._needs_module_lifecycle_functions()
            and not self._module_lifecycle_is_zero_cost_main_safe()
        ):
            return "module_lifecycle_boundary"
        if self._is_generic_function_template(func):
            return "generic_function_template"
        if not self._captured_values_support_zero_cost_fast_path(func, allow_by_ref=True):
            return "captured_value_storage_boundary"
        if not self._function_decorators_support_zero_cost_fast_path(func):
            return "decorator_boundary"
        if self._is_varargs_template(func):
            return "varargs_template"
        if self._is_kwargs_template(func):
            return "kwargs_template"
        for param in func.params:
            param_type = param.type_annotation or getattr(param, "resolved_type", None)
            if (
                not self._type_supports_zero_cost_fast_path(param_type)
                and not self._type_can_use_clean_callable_storage_context(param_type)
                and not self._type_is_top_level_vref_list(param_type)
                and not self._type_is_top_level_vref_dict_value(param_type)
                and not self._type_is_top_level_vref_tuple(param_type)
                and not self._type_is_clean_vref_storage_container(param_type)
            ):
                return f"unsupported_param_type:{param.name}"
        if (
            not self._type_supports_zero_cost_fast_path(func.return_type)
            and not self._type_can_use_clean_callable_storage_context(func.return_type)
            and not self._function_returns_clean_callable_list_value(func)
            and not self._function_returns_clean_callable_dict_value(func)
            and not self._function_returns_clean_callable_set_value(func)
            and not self._function_returns_clean_callable_tuple_value(func)
            and not self._function_returns_clean_callable_array_value(func)
            and not self._type_is_top_level_vref_list(func.return_type)
            and not self._type_is_top_level_vref_dict_value(func.return_type)
            and not self._type_is_top_level_vref_tuple(func.return_type)
            and not self._type_is_clean_vref_storage_container(func.return_type)
        ):
            return "unsupported_return_type"
        if self._function_supports_zero_cost_fast_path(func):
            return None
        if self._function_has_unsupported_catch_binding_payload_access(func):
            return "unsupported_catch_binding_payload_access"
        if self._function_has_unsupported_user_exception_payload_ref_escape(func):
            return "unsupported_user_exception_payload_ref_escape"
        return "unsupported_body_or_dynamic_abi_boundary"

    def _function_has_unsupported_catch_binding_payload_access(self, func: HirFunction) -> bool:
        clean_context = self._zero_cost_support_clean_context_from_function(func)
        for stmt in self._walk_statements(getattr(func, "body", []) or []):
            if not isinstance(stmt, HirTry):
                continue
            thrown_names = self._zero_cost_try_body_thrown_names(
                stmt,
                func,
                set(),
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_array_names=clean_context["callable_array"],
                clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
                clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
                clean_callable_tuple_iterator_names=clean_context["callable_tuple_iterator"],
                clean_callable_array_iterator_names=clean_context["callable_array_iterator"],
                clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
                legacy_callable_boundary_names=clean_context["legacy_callable_boundary"],
            )
            for caught_name, as_name, body in stmt.except_clauses:
                if self._zero_cost_catch_binding_needs_dynamic_payload(caught_name, as_name, body, thrown_names):
                    return True
        return False

    def _module_lifecycle_supports_zero_cost_fast_path(self, hir_module: HirModule) -> bool:
        for decl in hir_module.declarations:
            if getattr(decl, "_builtin_module", None):
                continue
            if isinstance(decl, HirFunction):
                continue
            if isinstance(decl, HirVarDecl):
                continue
            if isinstance(decl, HirClass):
                if self._is_generic_class_template(decl):
                    continue
                continue
            if isinstance(decl, HirProtocol):
                continue
            if isinstance(decl, HirTypeAlias):
                continue
            if isinstance(decl, HirModule):
                continue
            return False
        return self._module_lifecycle_is_zero_cost_main_safe()

    def _class_value_storage_supports_zero_cost_fast_path(self, cls: HirClass) -> bool:
        if self._exception_class_matches_builtin_base(cls.name):
            return True
        if not self._class_nominal_bases_support_zero_cost_storage(cls):
            return False
        return self._class_fields_support_zero_cost_fast_path(cls)

    def _class_nominal_bases_support_zero_cost_storage(
        self,
        cls: HirClass,
        seen: set[str] | None = None,
    ) -> bool:
        classes = getattr(self, "_classes", {})
        seen = set() if seen is None else seen
        for base_name in direct_nominal_base_names(cls):
            base = classes.get(base_name)
            if base is None:
                if self._missing_imported_dependency_base_supports_zero_cost_storage(cls):
                    continue
                return False
            if is_interface_only_class(base, classes):
                continue
            if base.name in seen:
                continue
            seen.add(base.name)
            if not self._class_fields_support_zero_cost_fast_path(base):
                return False
            if not self._class_nominal_bases_support_zero_cost_storage(base, seen):
                return False
        return True

    def _missing_imported_dependency_base_supports_zero_cost_storage(self, cls: HirClass) -> bool:
        """Allow imported dependency classes whose base layout is owned elsewhere.

        When a module consumes an imported class through type-object constructor
        tables, the current module may see the concrete class but not every
        nominal base declaration from the origin module. Rejecting that missing
        base would incorrectly force the caller onto the legacy exception ABI.
        Local classes still require all nominal bases to be present here.
        """

        origin_module = getattr(cls, "_origin_module_name", None)
        return origin_module is not None and origin_module != getattr(self, "_module_name", None)

    def _class_fields_support_zero_cost_fast_path(self, cls: HirClass) -> bool:
        fields = getattr(cls, "_field_types", {}) or getattr(cls, "_direct_field_types", {}) or {}
        return all(self._class_field_supports_zero_cost_fast_path(field_type) for field_type in fields.values())

    def _class_field_supports_zero_cost_fast_path(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirFuncType):
            return True
        if self._type_is_top_level_callable_tuple(typ):
            return True
        if self._type_is_top_level_callable_list(typ):
            return True
        if self._type_is_top_level_callable_dict_value(typ):
            return True
        if self._type_can_use_clean_callable_storage_context(typ):
            return True
        if self._type_is_top_level_vref_tuple(typ):
            return True
        if self._type_is_clean_vref_storage_container(typ):
            return True
        if isinstance(typ, (HirListType, HirDictType, HirSetType)):
            return False
        return (
            not self._type_contains_runtime_callable_storage(typ)
            and self._type_supports_zero_cost_fast_path(typ)
        )

    def _type_contains_runtime_callable_storage(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if isinstance(typ, HirFuncType):
            return True
        if isinstance(typ, HirConstType):
            return self._type_contains_runtime_callable_storage(typ.inner)
        if isinstance(typ, (HirRefType, HirCrefType, HirVrefType)):
            return self._type_contains_runtime_callable_storage(typ.inner)
        if isinstance(typ, HirArrayType):
            return self._type_contains_runtime_callable_storage(typ.inner)
        if isinstance(typ, HirListType):
            return self._type_contains_runtime_callable_storage(typ.inner)
        if isinstance(typ, HirDictType):
            return (
                self._type_contains_runtime_callable_storage(typ.key)
                or self._type_contains_runtime_callable_storage(typ.value)
            )
        if isinstance(typ, HirSetType):
            return self._type_contains_runtime_callable_storage(typ.inner)
        if isinstance(typ, HirTupleType):
            return any(self._type_contains_runtime_callable_storage(element) for element in typ.elements)
        if is_variant_family_type(typ):
            return any(self._type_contains_runtime_callable_storage(member) for member in typ.members)
        return False

    def _exception_class_matches_builtin_base(self, cls_name: str) -> bool:
        return exception_class_matches(
            cls_name,
            "BaseException",
            self._classes,
            direct_nominal_base_names,
        )

    def _function_supports_zero_cost_fast_path(self, func: HirFunction) -> bool:
        support_stack = getattr(self, "_zero_cost_support_stack", set())
        if id(func) in support_stack:
            return self._function_is_exception_record_identity_helper(func)
        self._zero_cost_support_stack = support_stack | {id(func)}
        try:
            return self._function_supports_zero_cost_fast_path_uncached(func)
        finally:
            self._zero_cost_support_stack = support_stack

    def _function_is_exception_record_identity_helper(self, func: HirFunction) -> bool:
        params = list(getattr(func, "params", []) or [])
        if len(params) != 1:
            return False
        param = params[0]
        if not self._is_exception_record_type(param.type_annotation or getattr(param, "resolved_type", None)):
            return False
        return self._function_is_exception_record_identity_return(func, param.name)

    def _function_supports_zero_cost_fast_path_uncached(self, func: HirFunction) -> bool:
        if self._is_legacy_callable_storage_target(func):
            return False
        if getattr(func, "_builtin_module", None):
            return True
        if self._lowered_function_name(func) in getattr(self, "_runtime_vref_method_names", set()):
            return False
        owner_class_name = getattr(func, "_owner_class_name", None)
        if (
            owner_class_name is not None
            and self._method_binds_receiver(func)
            and not self._method_owner_supports_zero_cost_fast_path(func, owner_class_name)
        ):
            return False
        if (
            func.name == "main"
            and self._function_contains_try(func)
            and self._needs_module_lifecycle_functions()
            and not self._module_lifecycle_is_zero_cost_main_safe()
        ):
            return False
        if (
            self._is_generic_function_template(func)
            or not self._captured_values_support_zero_cost_fast_path(func, allow_by_ref=True)
            or not self._function_decorators_support_zero_cost_fast_path(func)
        ):
            return False
        if self._is_varargs_template(func) or self._is_kwargs_template(func):
            return False
        for param in func.params:
            param_type = param.type_annotation or getattr(param, "resolved_type", None)
            if (
                not self._type_supports_zero_cost_fast_path(param_type)
                and not self._type_can_use_clean_callable_storage_context(param_type)
                and not self._type_is_top_level_vref_list(param_type)
                and not self._type_is_top_level_vref_dict_value(param_type)
                and not self._type_is_top_level_vref_tuple(param_type)
                and not self._type_is_clean_vref_storage_container(param_type)
            ):
                return False
        if (
            not self._type_supports_zero_cost_fast_path(func.return_type)
            and not self._type_can_use_clean_callable_storage_context(func.return_type)
            and not self._function_returns_clean_callable_list_value(func)
            and not self._function_returns_clean_callable_dict_value(func)
            and not self._function_returns_clean_callable_set_value(func)
            and not self._function_returns_clean_callable_tuple_value(func)
            and not self._type_is_top_level_vref_list(func.return_type)
            and not self._type_is_top_level_vref_dict_value(func.return_type)
            and not self._type_is_top_level_vref_tuple(func.return_type)
            and not self._type_is_clean_vref_storage_container(func.return_type)
        ):
            return False
        if self._function_has_unsupported_catch_binding_payload_access(func):
            return False
        if self._function_has_unsupported_user_exception_payload_ref_escape(func):
            return False
        if self._function_is_exception_record_identity_helper(func):
            return True
        prev_hir_func = getattr(self, "_current_hir_func", None)
        self._current_hir_func = func
        try:
            visiting: set[int] = set()
            zero_cost_try_raise_ids = self._zero_cost_try_nested_raise_ids(func.body, func, visiting)
            clean_context = self._zero_cost_support_clean_context_from_function(func)
            return self._function_body_supports_zero_cost_fast_path(
                func.body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                clean_context,
            )
        finally:
            self._current_hir_func = prev_hir_func

    def _zero_cost_support_clean_context_from_function(self, func: HirFunction) -> dict[str, set[str]]:
        return {
            "callable": self._clean_callable_param_names(func),
            "callable_list": self._clean_callable_list_param_names(func),
            "callable_dict": self._clean_callable_dict_param_names(func),
            "callable_set": self._clean_callable_set_param_names(func),
            "callable_tuple": self._clean_callable_tuple_param_names(func),
            "callable_array": self._clean_callable_array_param_names(func),
            "callable_list_iterator": set(),
            "callable_set_iterator": set(),
            "callable_tuple_iterator": set(),
            "callable_array_iterator": set(),
            "callable_dict_view_iterator": set(),
            "legacy_callable_boundary": self._legacy_callable_boundary_param_names(func),
            "vref_list_iterator": set(),
            "vref_dict_view_iterator": set(),
        }

    def _copy_zero_cost_support_clean_context(self, context: dict[str, set[str]]) -> dict[str, set[str]]:
        return {name: set(values) for name, values in context.items()}

    def _merge_zero_cost_support_clean_context(
        self,
        target: dict[str, set[str]],
        fallthrough_contexts: list[dict[str, set[str]]],
    ) -> None:
        if not fallthrough_contexts:
            return
        for name in target:
            target[name] = set.intersection(*(set(context[name]) for context in fallthrough_contexts))

    def _function_body_supports_zero_cost_fast_path(
        self,
        body,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        for stmt in body:
            if not self._function_stmt_supports_zero_cost_fast_path(
                stmt,
                func,
                visiting,
                zero_cost_try_raise_ids,
                clean_context,
            ):
                return False
            if not self._function_support_stmt_can_fallthrough(stmt):
                return True
        return True

    def _function_stmt_supports_zero_cost_fast_path(
        self,
        stmt,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not self._function_stmt_base_supports_zero_cost_fast_path(
            stmt,
            func,
            visiting,
            zero_cost_try_raise_ids,
            clean_context,
        ):
            return False
        if isinstance(stmt, HirTry):
            return True
        if isinstance(stmt, HirIf):
            return self._function_if_supports_zero_cost_fast_path(
                stmt,
                func,
                visiting,
                zero_cost_try_raise_ids,
                clean_context,
            )
        if isinstance(stmt, HirMatch):
            return self._function_match_supports_zero_cost_fast_path(
                stmt,
                func,
                visiting,
                zero_cost_try_raise_ids,
                clean_context,
            )
        if isinstance(stmt, HirWhile):
            if not self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, clean_context):
                return False
            body_context = self._copy_zero_cost_support_clean_context(clean_context)
            return self._function_body_supports_zero_cost_fast_path(
                stmt.body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                body_context,
            )
        if isinstance(stmt, HirFor):
            body_context = self._copy_zero_cost_support_clean_context(clean_context)
            self._update_zero_cost_support_context_from_for_targets(stmt, body_context)
            if not self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, body_context):
                return False
            return self._function_body_supports_zero_cost_fast_path(
                stmt.body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                body_context,
            )
        if isinstance(stmt, (HirFunction, HirTypeAlias)):
            return True
        self._update_zero_cost_support_context_from_linear_stmt(stmt, func, clean_context)
        return self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, clean_context)

    def _function_stmt_base_supports_zero_cost_fast_path(
        self,
        stmt,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if (
            self._stmt_uses_sequence_protocol_lowering(stmt)
            and not self._sequence_protocol_stmt_supports_zero_cost_fast_path(stmt)
        ):
            return False
        if (
            self._stmt_uses_iterator_protocol_lowering(stmt)
            and not self._iterator_protocol_stmt_supports_zero_cost_fast_path(stmt)
        ):
            return False
        if isinstance(stmt, HirTry):
            return self._try_supports_zero_cost_fast_path(
                stmt,
                current_func=func,
                visiting=visiting,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_array_names=clean_context["callable_array"],
                clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
                clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
                clean_callable_tuple_iterator_names=clean_context["callable_tuple_iterator"],
                clean_callable_array_iterator_names=clean_context["callable_array_iterator"],
                clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
                legacy_callable_boundary_names=clean_context["legacy_callable_boundary"],
            )
        if (
            isinstance(stmt, HirRaise)
            and id(stmt) not in zero_cost_try_raise_ids
            and not self._raise_supports_zero_cost_fast_path(
                stmt,
                visiting=visiting,
                current_func=func,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
                clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
                clean_callable_tuple_iterator_names=clean_context["callable_tuple_iterator"],
                clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
                legacy_callable_boundary_names=clean_context["legacy_callable_boundary"],
            )
        ):
            return False
        if isinstance(stmt, HirDel) and not self._del_stmt_supports_zero_cost_fast_path(stmt):
            return False
        if isinstance(stmt, HirVarDecl):
            return self._local_var_decl_supports_zero_cost_fast_path(
                stmt,
                func,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_array_names=clean_context["callable_array"],
                clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
                clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
                clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
                clean_callable_array_iterator_names=clean_context["callable_array_iterator"],
                clean_vref_list_iterator_names=clean_context["vref_list_iterator"],
                clean_vref_dict_view_iterator_names=clean_context["vref_dict_view_iterator"],
            )
        if isinstance(stmt, HirAssign) and not self._clean_callable_assignment_preserves_zero_cost_context(
            stmt,
            func,
            clean_context,
        ):
            return False
        return True

    def _clean_callable_assignment_preserves_zero_cost_context(
        self,
        stmt: HirAssign,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not isinstance(stmt.target, HirNameRef):
            return True
        target_name = stmt.target.name
        if target_name not in clean_context["callable"]:
            return True
        target_type = self._canonical_type(self._runtime_callable_assignment_target_type(stmt.target, func))
        if not isinstance(target_type, HirFuncType):
            return True
        return self._expr_is_clean_callable_value_or_storage_element(
            stmt.value,
            clean_callable_names=clean_context["callable"],
            clean_callable_list_names=clean_context["callable_list"],
            clean_callable_dict_names=clean_context["callable_dict"],
            clean_callable_tuple_names=clean_context["callable_tuple"],
            clean_callable_array_names=clean_context["callable_array"],
        )

    def _function_if_supports_zero_cost_fast_path(
        self,
        stmt: HirIf,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, clean_context):
            return False
        incoming = self._copy_zero_cost_support_clean_context(clean_context)
        fallthrough_contexts: list[dict[str, set[str]]] = []
        branch_bodies = [stmt.then_body, *(body for _cond, body in stmt.elif_clauses)]
        for body in branch_bodies:
            branch_context = self._copy_zero_cost_support_clean_context(incoming)
            if not self._function_body_supports_zero_cost_fast_path(
                body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                branch_context,
            ):
                return False
            if self._function_support_body_can_fallthrough(body):
                fallthrough_contexts.append(branch_context)
        if stmt.else_body:
            else_context = self._copy_zero_cost_support_clean_context(incoming)
            if not self._function_body_supports_zero_cost_fast_path(
                stmt.else_body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                else_context,
            ):
                return False
            if self._function_support_body_can_fallthrough(stmt.else_body):
                fallthrough_contexts.append(else_context)
        else:
            fallthrough_contexts.append(incoming)
        self._merge_zero_cost_support_clean_context(clean_context, fallthrough_contexts)
        return True

    def _function_match_supports_zero_cost_fast_path(
        self,
        stmt: HirMatch,
        func: HirFunction,
        visiting: set[int],
        zero_cost_try_raise_ids: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not self._function_stmt_expressions_support_zero_cost_fast_path(stmt, func, clean_context):
            return False
        incoming = self._copy_zero_cost_support_clean_context(clean_context)
        fallthrough_contexts: list[dict[str, set[str]]] = []
        has_unguarded_wildcard = False
        for case in stmt.cases:
            case_context = self._copy_zero_cost_support_clean_context(incoming)
            self._update_zero_cost_support_context_from_match_case(case, case_context)
            if not self._function_body_supports_zero_cost_fast_path(
                case.body,
                func,
                visiting,
                zero_cost_try_raise_ids,
                case_context,
            ):
                return False
            if self._function_support_body_can_fallthrough(case.body):
                fallthrough_contexts.append(case_context)
            if case.kind == "wildcard" and case.guard is None:
                has_unguarded_wildcard = True
        if not has_unguarded_wildcard:
            fallthrough_contexts.append(incoming)
        self._merge_zero_cost_support_clean_context(clean_context, fallthrough_contexts)
        return True

    def _update_zero_cost_support_context_from_match_case(
        self,
        case,
        clean_context: dict[str, set[str]],
    ) -> None:
        bind_name = getattr(case, "bind_name", None)
        if not bind_name:
            return
        bind_decl = getattr(case, "bind_decl", None)
        bind_type = self._canonical_type(getattr(bind_decl, "resolved_type", None) or getattr(case, "pattern_type", None))
        if isinstance(bind_type, HirFuncType):
            clean_context["callable"].add(bind_name)
            return
        if self._type_is_top_level_callable_list(bind_type):
            clean_context["callable_list"].add(bind_name)
            return
        if self._type_is_top_level_callable_dict_value(bind_type):
            clean_context["callable_dict"].add(bind_name)
            return
        if self._type_is_top_level_callable_set(bind_type):
            clean_context["callable_set"].add(bind_name)
            return
        if self._type_is_top_level_callable_tuple(bind_type):
            clean_context["callable_tuple"].add(bind_name)

    def _function_stmt_expressions_support_zero_cost_fast_path(
        self,
        stmt,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> bool:
        if self._stmt_uses_dynamic_exception_abi_call(
            stmt,
            current_func=func,
            clean_callable_names=clean_context["callable"],
            clean_callable_list_names=clean_context["callable_list"],
            clean_callable_dict_names=clean_context["callable_dict"],
            clean_callable_set_names=clean_context["callable_set"],
            clean_callable_tuple_names=clean_context["callable_tuple"],
            clean_callable_array_names=clean_context["callable_array"],
            clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
            clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
            clean_callable_tuple_iterator_names=clean_context["callable_tuple_iterator"],
            clean_callable_array_iterator_names=clean_context["callable_array_iterator"],
            clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary"],
            allow_clean_vref_dispatch=True,
        ):
            return False
        return not self._stmt_calls_explicit_exception_abi_function(
            stmt,
            func,
            clean_callable_names=clean_context["callable"],
            clean_callable_list_names=clean_context["callable_list"],
            clean_callable_dict_names=clean_context["callable_dict"],
            clean_callable_set_names=clean_context["callable_set"],
            clean_callable_tuple_names=clean_context["callable_tuple"],
            clean_callable_array_names=clean_context["callable_array"],
            clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
            clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
            clean_callable_tuple_iterator_names=clean_context["callable_tuple_iterator"],
            clean_callable_array_iterator_names=clean_context["callable_array_iterator"],
            clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
            legacy_callable_boundary_names=clean_context["legacy_callable_boundary"],
        )

    def _update_zero_cost_support_context_from_for_targets(
        self,
        stmt: HirFor,
        clean_context: dict[str, set[str]],
    ) -> None:
        clean_context["callable"].update(
            self._clean_callable_targets_from_dict_view_loop(stmt, clean_context["callable_dict"])
        )
        clean_context["callable_list"].update(
            self._clean_callable_list_targets_from_dict_view_loop(stmt, clean_context["callable_dict"])
        )
        clean_context["callable_dict"].update(
            self._clean_callable_dict_targets_from_dict_view_loop(stmt, clean_context["callable_dict"])
        )
        clean_context["callable_list"].update(
            self._clean_callable_list_targets_from_list_loop(
                stmt,
                clean_context["callable_list"],
                clean_context["callable_tuple"],
                clean_context["callable_dict"],
            )
        )
        clean_context["callable_dict"].update(
            self._clean_callable_dict_targets_from_list_loop(
                stmt,
                clean_context["callable_list"],
                clean_context["callable_tuple"],
                clean_context["callable_dict"],
            )
        )
        clean_context["callable_tuple"].update(
            self._clean_callable_tuple_targets_from_dict_items_loop(stmt, clean_context["callable_dict"])
        )
        clean_context["callable"].update(
            self._clean_callable_targets_from_set_loop(stmt, clean_context["callable_set"])
        )
        clean_context["callable"].update(
            self._clean_callable_targets_from_set_iterator_loop(stmt, clean_context["callable_set_iterator"])
        )
        clean_context["callable"].update(
            self._clean_callable_targets_from_tuple_loop(stmt, clean_context["callable_tuple"])
        )
        clean_context["callable"].update(
            self._clean_callable_targets_from_array_loop(stmt, clean_context["callable_array"])
        )
        clean_context["callable"].update(
            self._clean_callable_targets_from_list_iterator_loop(stmt, clean_context["callable_list_iterator"])
        )
        clean_context["callable_list"].update(
            self._clean_callable_list_targets_from_list_iterator_loop(
                stmt,
                clean_context["callable_list_iterator"],
            )
        )
        clean_context["callable_dict"].update(
            self._clean_callable_dict_targets_from_list_iterator_loop(
                stmt,
                clean_context["callable_list_iterator"],
            )
        )
        clean_context["callable"].update(
            self._clean_callable_targets_from_tuple_iterator_loop(
                stmt,
                clean_context["callable_tuple"],
                clean_context["callable_tuple_iterator"],
            )
        )
        clean_context["callable"].update(
            self._clean_callable_targets_from_array_iterator_loop(
                stmt,
                clean_context["callable_array"],
                clean_context["callable_array_iterator"],
            )
        )
        clean_context["callable"].update(
            self._clean_callable_targets_from_dict_view_iterator_loop(
                stmt,
                clean_context["callable_dict"],
                clean_context["callable_dict_view_iterator"],
            )
        )
        clean_context["callable_list"].update(
            self._clean_callable_list_targets_from_dict_view_iterator_loop(
                stmt,
                clean_context["callable_dict"],
                clean_context["callable_dict_view_iterator"],
            )
        )
        clean_context["callable_dict"].update(
            self._clean_callable_dict_targets_from_dict_view_iterator_loop(
                stmt,
                clean_context["callable_dict"],
                clean_context["callable_dict_view_iterator"],
            )
        )
        clean_context["callable_tuple"].update(
            self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                stmt,
                clean_context["callable_dict"],
                clean_context["callable_dict_view_iterator"],
            )
        )

    def _update_zero_cost_support_context_from_linear_stmt(
        self,
        stmt,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> None:
        if isinstance(stmt, HirFor):
            self._update_zero_cost_support_context_from_for_targets(stmt, clean_context)
        if isinstance(stmt, HirVarDecl):
            self._update_zero_cost_support_context_from_var_decl(stmt, func, clean_context)
        if isinstance(stmt, HirAssign):
            self._update_zero_cost_support_context_from_assign(stmt, clean_context)
        self._update_clean_callable_context_from_stmt(
            stmt,
            clean_context["callable"],
            clean_callable_list_names=clean_context["callable_list"],
            clean_callable_dict_names=clean_context["callable_dict"],
            clean_callable_set_names=clean_context["callable_set"],
            clean_callable_tuple_names=clean_context["callable_tuple"],
            clean_callable_array_names=clean_context["callable_array"],
            clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
            clean_callable_set_iterator_names=clean_context["callable_set_iterator"],
            clean_callable_tuple_iterator_names=clean_context["callable_tuple_iterator"],
            clean_callable_array_iterator_names=clean_context["callable_array_iterator"],
            clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
        )

    def _update_zero_cost_support_context_from_var_decl(
        self,
        stmt: HirVarDecl,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> None:
        decl_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
        if self._list_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_list_names=clean_context["callable_list"],
            clean_tuple_names=clean_context["callable_tuple"],
            clean_dict_names=clean_context["callable_dict"],
        ):
            clean_context["callable_list"].add(stmt.name)
        else:
            clean_context["callable_list"].discard(stmt.name)
        if self._dict_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_list_names=clean_context["callable_list"],
            clean_dict_names=clean_context["callable_dict"],
            clean_tuple_names=clean_context["callable_tuple"],
        ):
            clean_context["callable_dict"].add(stmt.name)
        else:
            clean_context["callable_dict"].discard(stmt.name)
        if self._set_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_context["callable_set"],
        ):
            clean_context["callable_set"].add(stmt.name)
        else:
            clean_context["callable_set"].discard(stmt.name)
        if self._tuple_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_context["callable_tuple"],
            clean_list_names=clean_context["callable_list"],
            clean_dict_names=clean_context["callable_dict"],
        ):
            clean_context["callable_tuple"].add(stmt.name)
        else:
            clean_context["callable_tuple"].discard(stmt.name)
        if self._array_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_context["callable_array"],
        ):
            clean_context["callable_array"].add(stmt.name)
        else:
            clean_context["callable_array"].discard(stmt.name)
        if self._tuple_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_tuple"],
            clean_context["callable_tuple_iterator"],
        ):
            clean_context["callable_tuple_iterator"].add(stmt.name)
        else:
            clean_context["callable_tuple_iterator"].discard(stmt.name)
        if self._array_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_array"],
            clean_context["callable_array_iterator"],
        ):
            clean_context["callable_array_iterator"].add(stmt.name)
        else:
            clean_context["callable_array_iterator"].discard(stmt.name)
        if self._list_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_list"],
            clean_context["callable_list_iterator"],
            clean_context["callable_dict"],
            clean_context["callable_tuple"],
        ):
            clean_context["callable_list_iterator"].add(stmt.name)
        else:
            clean_context["callable_list_iterator"].discard(stmt.name)
        if self._set_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_set"],
            clean_context["callable_set_iterator"],
        ):
            clean_context["callable_set_iterator"].add(stmt.name)
        else:
            clean_context["callable_set_iterator"].discard(stmt.name)
        if self._dict_view_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_dict"],
            clean_context["callable_dict_view_iterator"],
        ):
            clean_context["callable_dict_view_iterator"].add(stmt.name)
        else:
            clean_context["callable_dict_view_iterator"].discard(stmt.name)
        if self._list_iterator_decl_uses_clean_vref_storage(stmt, clean_context["vref_list_iterator"]):
            clean_context["vref_list_iterator"].add(stmt.name)
        else:
            clean_context["vref_list_iterator"].discard(stmt.name)
        if self._dict_view_iterator_decl_uses_clean_vref_storage(stmt, clean_context["vref_dict_view_iterator"]):
            clean_context["vref_dict_view_iterator"].add(stmt.name)
        else:
            clean_context["vref_dict_view_iterator"].discard(stmt.name)
        if isinstance(self._canonical_type(decl_type), HirFuncType):
            force_legacy_callable_storage = self._callable_decl_has_later_legacy_redefinition(stmt, func)
            initializer_is_clean_callable = self._expr_is_clean_callable_value_or_storage_element(
                stmt.initializer,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_array_names=clean_context["callable_array"],
            )
            initializer_alias_target = getattr(stmt, "_function_alias", None)
            initializer_is_clean_callable = (
                initializer_is_clean_callable
                or self._callable_target_can_use_clean_abi(initializer_alias_target)
            )
            initializer_is_legacy_boundary = self._expr_is_legacy_callable_boundary_source(stmt.initializer)
            if not force_legacy_callable_storage and initializer_is_clean_callable:
                clean_context["callable"].add(stmt.name)
            else:
                clean_context["callable"].discard(stmt.name)
            if initializer_is_legacy_boundary or (force_legacy_callable_storage and initializer_is_clean_callable):
                clean_context["legacy_callable_boundary"].add(stmt.name)
            else:
                clean_context["legacy_callable_boundary"].discard(stmt.name)

    def _update_zero_cost_support_context_from_assign(
        self,
        stmt: HirAssign,
        clean_context: dict[str, set[str]],
    ) -> None:
        target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
        target_type = (
            self._canonical_type(self._runtime_callable_assignment_target_type(stmt.target, None))
            if target_name
            else None
        )
        if target_name and isinstance(target_type, HirFuncType):
            if self._expr_is_clean_callable_value_or_storage_element(
                stmt.value,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_array_names=clean_context["callable_array"],
            ):
                clean_context["callable"].add(target_name)
            else:
                clean_context["callable"].discard(target_name)
            if self._expr_is_legacy_callable_boundary_source(stmt.value):
                clean_context["legacy_callable_boundary"].add(target_name)
            else:
                clean_context["legacy_callable_boundary"].discard(target_name)
        if target_name and isinstance(target_type, HirListType):
            if self._expr_is_clean_callable_list_value(
                stmt.value,
                clean_context["callable"],
                clean_context["callable_list"],
                clean_context["callable_tuple"],
                clean_context["callable_dict"],
            ):
                clean_context["callable_list"].add(target_name)
            else:
                clean_context["callable_list"].discard(target_name)
        if target_name and isinstance(target_type, HirDictType):
            if self._expr_is_clean_callable_dict_value(
                stmt.value,
                clean_context["callable"],
                clean_context["callable_dict"],
                clean_context["callable_tuple"],
                clean_context["callable_list"],
            ):
                clean_context["callable_dict"].add(target_name)
            else:
                clean_context["callable_dict"].discard(target_name)
        if target_name and isinstance(target_type, HirSetType):
            if self._expr_is_clean_callable_set_value(
                stmt.value,
                clean_context["callable"],
                clean_context["callable_set"],
            ):
                clean_context["callable_set"].add(target_name)
            else:
                clean_context["callable_set"].discard(target_name)
        if target_name and isinstance(target_type, HirTupleType):
            if self._expr_is_clean_callable_tuple_value(
                stmt.value,
                clean_context["callable"],
                clean_context["callable_tuple"],
                clean_list_names=clean_context["callable_list"],
                clean_dict_names=clean_context["callable_dict"],
            ):
                clean_context["callable_tuple"].add(target_name)
            else:
                clean_context["callable_tuple"].discard(target_name)
        if target_name and isinstance(target_type, HirArrayType):
            if self._expr_is_clean_callable_array_value(
                stmt.value,
                clean_context["callable"],
                clean_context["callable_array"],
            ):
                clean_context["callable_array"].add(target_name)
            else:
                clean_context["callable_array"].discard(target_name)
        if target_name and self._is_tuple_iterator_type(target_type):
            if self._expr_is_clean_callable_tuple_iterator_value(
                stmt.value,
                clean_context["callable_tuple"],
                clean_context["callable_tuple_iterator"],
            ):
                clean_context["callable_tuple_iterator"].add(target_name)
            else:
                clean_context["callable_tuple_iterator"].discard(target_name)
        if target_name and self._is_array_iterator_type(target_type):
            if self._expr_is_clean_callable_array_iterator_value(
                stmt.value,
                clean_context["callable_array"],
                clean_context["callable_array_iterator"],
            ):
                clean_context["callable_array_iterator"].add(target_name)
            else:
                clean_context["callable_array_iterator"].discard(target_name)
        if target_name and self._is_list_iterator_type(target_type):
            if self._expr_is_clean_callable_list_iterator_value(
                stmt.value,
                clean_context["callable_list"],
                clean_context["callable_list_iterator"],
                clean_context["callable_dict"],
                clean_context["callable_tuple"],
            ):
                clean_context["callable_list_iterator"].add(target_name)
            else:
                clean_context["callable_list_iterator"].discard(target_name)
        if target_name and self._is_set_iterator_type(target_type):
            if self._expr_is_clean_callable_set_iterator_value(
                stmt.value,
                clean_context["callable_set"],
                clean_context["callable_set_iterator"],
            ):
                clean_context["callable_set_iterator"].add(target_name)
            else:
                clean_context["callable_set_iterator"].discard(target_name)
        if target_name and self._is_dict_view_iterator_type(target_type):
            if self._expr_is_clean_callable_dict_view_iterator_value(
                stmt.value,
                clean_context["callable_dict"],
                clean_context["callable_dict_view_iterator"],
            ):
                clean_context["callable_dict_view_iterator"].add(target_name)
            else:
                clean_context["callable_dict_view_iterator"].discard(target_name)
        if target_name in clean_context["vref_list_iterator"] and not self._expr_is_clean_vref_list_iterator_value(
            stmt.value,
            clean_context["vref_list_iterator"],
        ):
            clean_context["vref_list_iterator"].discard(target_name)
        if target_name in clean_context["vref_dict_view_iterator"] and not self._expr_is_clean_vref_dict_view_iterator_value(
            stmt.value,
            clean_context["vref_dict_view_iterator"],
        ):
            clean_context["vref_dict_view_iterator"].discard(target_name)

    def _function_support_body_can_fallthrough(self, body) -> bool:
        for stmt in body:
            if not self._function_support_stmt_can_fallthrough(stmt):
                return False
        return True

    def _function_support_stmt_can_fallthrough(self, stmt) -> bool:
        if isinstance(stmt, (HirReturn, HirRaise, HirBreak, HirContinue)):
            return False
        if isinstance(stmt, HirIf):
            branch_bodies = [stmt.then_body, *(body for _cond, body in stmt.elif_clauses)]
            if not stmt.else_body:
                return True
            return any(
                self._function_support_body_can_fallthrough(body)
                for body in [*branch_bodies, stmt.else_body]
            )
        if isinstance(stmt, HirMatch):
            if any(case.kind == "wildcard" and case.guard is None for case in stmt.cases):
                return any(self._function_support_body_can_fallthrough(case.body) for case in stmt.cases)
            return True
        if isinstance(stmt, HirWhile):
            return True
        if isinstance(stmt, HirTry):
            if stmt.finally_body and not self._function_support_body_can_fallthrough(stmt.finally_body):
                return False
            return True
        return True

    def _del_stmt_supports_zero_cost_fast_path(self, stmt: HirDel) -> bool:
        target_type = self._canonical_type(getattr(stmt.target, "resolved_type", None))
        if not isinstance(target_type, HirRefType):
            return False
        inner = self._canonical_type(target_type.inner)
        if isinstance(inner, HirArrayType):
            return self._type_supports_zero_cost_fast_path(
                inner.inner,
                allow_top_level_dynamic_data=False,
            )
        if isinstance(inner, HirUnresolvedType) and inner.name in getattr(self, "_classes", {}):
            return self._class_ref_supports_zero_cost_fast_path(self._classes[inner.name])
        return False

    def _function_decorators_support_zero_cost_fast_path(self, func: HirFunction) -> bool:
        calls = getattr(func, "decorator_calls", None) or []
        names = set(getattr(func, "decorators", None) or [])
        if not calls and not names:
            return True
        if getattr(func, "_owner_class_name", None) or (func.params and func.params[0].name == "self"):
            return self._method_decorators_support_zero_cost_fast_path(func)
        if calls:
            return all(
                decorators_mark_overload([decorator])
                or decorators_mark_interface([decorator])
                or decorators_mark_staticmethod([decorator])
                for decorator in calls
            )
        return names <= {"staticmethod", "overload", "interface"}

    def _method_decorators_support_zero_cost_fast_path(self, func: HirFunction) -> bool:
        calls = getattr(func, "decorator_calls", None) or []
        names = set(getattr(func, "decorators", None) or [])
        if calls:
            return all(
                decorators_mark_const_method([decorator])
                or decorators_mark_staticmethod([decorator])
                or decorators_mark_overload([decorator])
                or decorators_mark_interface([decorator])
                for decorator in calls
            )
        return names <= {"const", "staticmethod", "overload", "interface"}

    def _class_methods_support_zero_cost_fast_path(self, class_name: str) -> bool:
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return False
        if self._exception_class_matches_builtin_base(class_name):
            return True
        if not self._class_fields_support_zero_cost_fast_path(cls):
            return False
        return True

    def _method_owner_supports_zero_cost_fast_path(self, func: HirFunction, class_name: str) -> bool:
        if self._class_methods_support_zero_cost_fast_path(class_name):
            return True
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return False
        if self._exception_class_matches_builtin_base(class_name):
            return True
        if func.name == "__del__":
            return False
        return True

    def _mark_clean_callable_field_storage(self, hir_module: HirModule) -> None:
        for decl in hir_module.declarations:
            if not isinstance(decl, HirClass):
                continue
            clean_fields: set[str] = set()
            clean_tuple_fields: dict[str, tuple[str | None, ...]] = {}
            clean_list_fields: dict[str, str] = {}
            clean_list_list_fields: dict[str, str] = {}
            clean_list_tuple_fields: dict[str, tuple[str | None, ...]] = {}
            clean_dict_fields: dict[str, str] = {}
            clean_dict_list_fields: dict[str, str] = {}
            clean_dict_tuple_fields: dict[str, tuple[str | None, ...]] = {}
            clean_storage_fields = {}
            if (
                not self._is_generic_class_template(decl)
                and self._class_value_storage_supports_zero_cost_fast_path(decl)
            ):
                fields = getattr(decl, "_field_types", {}) or getattr(decl, "_direct_field_types", {}) or {}
                clean_storage_fields = {
                    name: storage_abi
                    for name, field_type in fields.items()
                    if (storage_abi := self._callable_storage_abi_for_clean_signature(field_type)) is not None
                }
                projected_field_metadata = {
                    name: project_callable_storage_fields_for_abi(storage_abi)
                    for name, storage_abi in clean_storage_fields.items()
                }
                clean_fields = {
                    name
                    for name, metadata in projected_field_metadata.items()
                    if metadata.get("callable_abi") == "clean"
                }
                clean_tuple_fields = {
                    name: metadata["tuple_elem_callable_abis"]
                    for name, metadata in projected_field_metadata.items()
                    if metadata.get("tuple_elem_callable_abis") is not None
                }
                clean_list_fields = {
                    name: metadata["elem_callable_abi"]
                    for name, metadata in projected_field_metadata.items()
                    if metadata.get("elem_callable_abi") == "clean"
                }
                clean_list_list_fields = {
                    name: metadata["elem_list_elem_callable_abi"]
                    for name, metadata in projected_field_metadata.items()
                    if metadata.get("elem_list_elem_callable_abi") == "clean"
                }
                clean_list_tuple_fields = {
                    name: metadata["elem_tuple_elem_callable_abis"]
                    for name, metadata in projected_field_metadata.items()
                    if metadata.get("elem_tuple_elem_callable_abis") is not None
                }
                clean_dict_fields = {
                    name: metadata["value_callable_abi"]
                    for name, metadata in projected_field_metadata.items()
                    if metadata.get("value_callable_abi") == "clean"
                }
                clean_dict_list_fields = {
                    name: metadata["value_list_elem_callable_abi"]
                    for name, metadata in projected_field_metadata.items()
                    if metadata.get("value_list_elem_callable_abi") == "clean"
                }
                clean_dict_tuple_fields = {
                    name: metadata["value_tuple_elem_callable_abis"]
                    for name, metadata in projected_field_metadata.items()
                    if metadata.get("value_tuple_elem_callable_abis") is not None
                }
            decl._clean_callable_field_names = clean_fields
            decl._clean_callable_tuple_field_abis = clean_tuple_fields
            decl._clean_callable_list_field_abis = clean_list_fields
            decl._clean_callable_list_list_field_abis = clean_list_list_fields
            decl._clean_callable_list_tuple_field_abis = clean_list_tuple_fields
            decl._clean_callable_dict_field_abis = clean_dict_fields
            decl._clean_callable_dict_list_field_abis = clean_dict_list_fields
            decl._clean_callable_dict_tuple_field_abis = clean_dict_tuple_fields
            decl._clean_callable_field_storage_abis = clean_storage_fields

    def _class_field_clean_callable_storage_abi(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ):
        if self._callable_storage_abi_for_clean_signature(field_type) is None:
            return None
        if class_name is None:
            return self._clean_callable_field_metadata_without_class_hint(
                field_name,
                field_type,
                "_clean_callable_field_storage_abis",
            )
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return None
        return getattr(cls, "_clean_callable_field_storage_abis", {}).get(field_name)

    def _class_field_clean_callable_storage_abi_kind(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
        expected_kind: str,
    ) -> bool:
        abi = self._class_field_clean_callable_storage_abi(class_name, field_name, field_type)
        return abi is not None and getattr(abi, "kind", None) == expected_kind

    def _class_field_uses_clean_callable_storage(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> bool:
        field_type = self._canonical_type(field_type)
        if not isinstance(field_type, HirFuncType):
            return False
        if class_name is None:
            return self._clean_callable_field_name_without_class_hint(
                field_name,
                field_type,
                "_clean_callable_field_names",
            )
        cls = getattr(self, "_classes", {}).get(class_name)
        return field_name in (getattr(cls, "_clean_callable_field_names", set()) if cls is not None else set())

    def _clean_callable_field_name_without_class_hint(
        self,
        field_name: str,
        field_type: HirType | None,
        attr_name: str,
    ) -> bool:
        return self._clean_callable_field_metadata_without_class_hint(
            field_name,
            field_type,
            attr_name,
            set_metadata=True,
        ) is True

    def _clean_callable_field_metadata_without_class_hint(
        self,
        field_name: str,
        field_type: HirType | None,
        attr_name: str,
        *,
        set_metadata: bool = False,
    ):
        if field_type is None:
            return None
        canonical_field_type = self._canonical_type(field_type)
        matches = []
        for cls in getattr(self, "_classes", {}).values():
            fields = getattr(cls, "_field_types", {}) or getattr(cls, "_direct_field_types", {}) or {}
            if field_name not in fields:
                continue
            if repr(self._canonical_type(fields[field_name])) != repr(canonical_field_type):
                continue
            metadata = getattr(cls, attr_name, set() if set_metadata else {})
            if set_metadata:
                if field_name in metadata:
                    matches.append(True)
            elif field_name in metadata:
                matches.append(metadata[field_name])
        return matches[0] if len(matches) == 1 else None

    def _class_field_clean_callable_tuple_abis(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if self._tuple_type_callable_abis_for_clean_signature(field_type) is None:
            return None
        if class_name is None:
            return self._clean_callable_field_metadata_without_class_hint(
                field_name,
                field_type,
                "_clean_callable_tuple_field_abis",
            )
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return None
        return getattr(cls, "_clean_callable_tuple_field_abis", {}).get(field_name)

    def _class_field_uses_clean_callable_tuple_storage(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> bool:
        return self._class_field_clean_callable_tuple_abis(class_name, field_name, field_type) is not None

    def _class_field_clean_callable_list_elem_abi(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> str | None:
        field_type = self._canonical_type(field_type)
        if not (
            isinstance(field_type, HirListType)
            and isinstance(self._canonical_type(field_type.inner), HirFuncType)
        ):
            return None
        if class_name is None:
            return self._clean_callable_field_metadata_without_class_hint(
                field_name,
                field_type,
                "_clean_callable_list_field_abis",
            )
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return None
        return getattr(cls, "_clean_callable_list_field_abis", {}).get(field_name)

    def _class_field_clean_callable_list_tuple_abis(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if self._list_elem_tuple_callable_abis_for_clean_signature(field_type) is None:
            return None
        if class_name is None:
            return self._clean_callable_field_metadata_without_class_hint(
                field_name,
                field_type,
                "_clean_callable_list_tuple_field_abis",
            )
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return None
        return getattr(cls, "_clean_callable_list_tuple_field_abis", {}).get(field_name)

    def _class_field_clean_callable_list_list_elem_abi(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> str | None:
        if self._list_elem_list_elem_callable_abi_for_clean_signature(field_type) != "clean":
            return None
        if class_name is None:
            return self._clean_callable_field_metadata_without_class_hint(
                field_name,
                field_type,
                "_clean_callable_list_list_field_abis",
            )
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return None
        return getattr(cls, "_clean_callable_list_list_field_abis", {}).get(field_name)

    def _class_field_clean_callable_dict_value_abi(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> str | None:
        if self._dict_value_callable_abi_for_clean_signature(field_type) != "clean":
            return None
        if class_name is None:
            return self._clean_callable_field_metadata_without_class_hint(
                field_name,
                field_type,
                "_clean_callable_dict_field_abis",
            )
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return None
        return getattr(cls, "_clean_callable_dict_field_abis", {}).get(field_name)

    def _class_field_clean_callable_dict_tuple_abis(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> tuple[str | None, ...] | None:
        if self._dict_value_tuple_callable_abis_for_clean_signature(field_type) is None:
            return None
        if class_name is None:
            return self._clean_callable_field_metadata_without_class_hint(
                field_name,
                field_type,
                "_clean_callable_dict_tuple_field_abis",
            )
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return None
        return getattr(cls, "_clean_callable_dict_tuple_field_abis", {}).get(field_name)

    def _class_field_clean_callable_dict_list_elem_abi(
        self,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> str | None:
        if self._dict_value_list_elem_callable_abi_for_clean_signature(field_type) != "clean":
            return None
        if class_name is None:
            return self._clean_callable_field_metadata_without_class_hint(
                field_name,
                field_type,
                "_clean_callable_dict_list_field_abis",
            )
        cls = getattr(self, "_classes", {}).get(class_name)
        if cls is None:
            return None
        return getattr(cls, "_clean_callable_dict_list_field_abis", {}).get(field_name)

    def _zero_cost_try_nested_raise_ids(
        self,
        body,
        current_func: HirFunction,
        visiting: set[int],
    ) -> set[int]:
        raise_ids: set[int] = set()
        for stmt in self._walk_statements(body):
            if not isinstance(stmt, HirTry):
                continue
            clean_context = self._clean_callable_context_before_try(stmt, current_func)
            if not self._try_supports_zero_cost_fast_path(
                stmt,
                current_func=current_func,
                visiting=visiting,
                **clean_context,
            ):
                continue
            for nested in self._walk_statements(stmt.body):
                if isinstance(nested, HirRaise):
                    raise_ids.add(id(nested))
            for _, _, except_body in stmt.except_clauses:
                for nested in self._walk_statements(except_body):
                    if isinstance(nested, HirRaise):
                        raise_ids.add(id(nested))
        return raise_ids

    def _stmt_uses_iterator_protocol_lowering(self, stmt) -> bool:
        return (
            isinstance(stmt, HirFor)
            and getattr(stmt, "_iterator_iter_func", None) is not None
            and getattr(stmt, "_iterator_next_func", None) is not None
        )

    def _stmt_uses_sequence_protocol_lowering(self, stmt) -> bool:
        return (
            isinstance(stmt, HirFor)
            and getattr(stmt, "_sequence_len_func", None) is not None
            and getattr(stmt, "_sequence_getitem_func", None) is not None
        )

    def _sequence_protocol_stmt_supports_zero_cost_fast_path(self, stmt) -> bool:
        len_method = getattr(stmt, "_sequence_len_func", None)
        getitem_method = getattr(stmt, "_sequence_getitem_func", None)
        return self._sequence_protocol_methods_support_zero_cost_fast_path(
            len_method,
            getitem_method,
        )

    def _sequence_protocol_methods_support_zero_cost_fast_path(
        self,
        len_method,
        getitem_method,
    ) -> bool:
        return (
            self._sequence_protocol_method_supports_zero_cost_fast_path(len_method)
            and self._sequence_protocol_method_supports_zero_cost_fast_path(getitem_method)
        )

    def _sequence_protocol_method_supports_zero_cost_fast_path(
        self,
        method,
    ) -> bool:
        if not isinstance(method, HirFunction):
            return False
        return self._function_supports_zero_cost_fast_path(method)

    def _iterator_protocol_stmt_supports_zero_cost_fast_path(self, stmt) -> bool:
        iter_method = getattr(stmt, "_iterator_iter_func", None)
        next_method = getattr(stmt, "_iterator_next_func", None)
        if not isinstance(iter_method, HirFunction) or not isinstance(next_method, HirFunction):
            return False
        if not self._iterator_iter_method_supports_zero_cost_fast_path(iter_method):
            return False
        if not self._iterator_next_method_supports_zero_cost_fast_path(next_method):
            return False
        return True

    def _iterator_iter_method_supports_zero_cost_fast_path(
        self,
        method,
    ) -> bool:
        if not isinstance(method, HirFunction):
            return False
        return self._function_supports_zero_cost_fast_path(method)

    def _iterator_next_method_supports_zero_cost_fast_path(
        self,
        method,
    ) -> bool:
        if not isinstance(method, HirFunction):
            return False
        return self._function_supports_zero_cost_fast_path(method)

    def _local_var_decl_supports_zero_cost_fast_path(
        self,
        stmt: HirVarDecl,
        current_func: HirFunction,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_vref_list_iterator_names: set[str] | None = None,
        clean_vref_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = getattr(stmt, "resolved_type", None) or stmt.type_annotation
        typ = self._canonical_type(typ)
        if isinstance(typ, HirFuncType):
            if stmt.initializer is None:
                return True
            if (
                self._callable_decl_has_later_legacy_redefinition(stmt, current_func)
                and (
                    self._expr_is_legacy_callable_boundary_source(stmt.initializer)
                    or self._expr_is_clean_callable_value_or_storage_element(
                        stmt.initializer,
                        clean_callable_names=clean_callable_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                        clean_callable_tuple_names=clean_callable_tuple_names,
                        clean_callable_array_names=clean_callable_array_names,
                    )
                    or self._callable_target_can_use_clean_abi(getattr(stmt, "_function_alias", None))
                )
            ):
                return True
            clean_callable_names = (
                self._clean_callable_param_names(current_func)
                if clean_callable_names is None
                else clean_callable_names
            )
            if (
                stmt.name not in clean_callable_names
                and self._expr_is_legacy_callable_boundary_source(stmt.initializer)
            ):
                return True
            return self._expr_is_clean_callable_value_or_storage_element(
                stmt.initializer,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
            )
        if self._type_supports_zero_cost_fast_path(typ):
            return True
        storage_abi = self._callable_storage_abi_for_clean_signature(typ)
        if storage_abi is not None:
            if stmt.initializer is None:
                return True
            if self._expr_matches_clean_callable_storage(
                stmt.initializer,
                typ,
                storage_abi,
                self._clean_callable_param_names(current_func),
            ):
                return True
        if isinstance(typ, HirTupleType) and self._tuple_decl_uses_clean_callable_storage(
            stmt,
            self._clean_callable_param_names(current_func),
            clean_callable_tuple_names,
        ):
            return True
        if self._type_is_top_level_vref_tuple(typ) and not self._expr_creates_cleanup_temporary(stmt.initializer):
            return True
        if self._dict_view_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_dict_names,
            clean_callable_dict_view_iterator_names,
        ):
            return True
        if self._list_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_list_names,
            clean_callable_list_iterator_names,
            clean_callable_dict_names,
            clean_callable_tuple_names,
        ):
            return True
        if self._set_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_set_names,
            clean_callable_set_iterator_names,
        ):
            return True
        if self._array_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_callable_array_names,
            clean_callable_array_iterator_names,
        ):
            return True
        if self._list_iterator_decl_uses_clean_vref_storage(stmt, clean_vref_list_iterator_names):
            return True
        if self._dict_view_iterator_decl_uses_clean_vref_storage(stmt, clean_vref_dict_view_iterator_names):
            return True
        if self._type_is_clean_vref_storage_container(typ):
            return self._function_allows_owned_runtime_container_fast_path(current_func)
        if self._local_exact_class_value_decl_supports_zero_cost_fast_path(stmt, typ):
            return True
        if not isinstance(typ, (HirListType, HirDictType, HirSetType)):
            return False
        if self._list_decl_uses_clean_callable_storage(
            stmt,
            self._clean_callable_param_names(current_func),
            clean_callable_list_names,
            clean_callable_tuple_names,
        ):
            return self._function_signature_supports_no_unwind_container_fast_path(current_func)
        if self._dict_decl_uses_clean_callable_storage(
            stmt,
            self._clean_callable_param_names(current_func),
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
            clean_tuple_names=clean_callable_tuple_names,
        ):
            return self._function_signature_supports_no_unwind_container_fast_path(current_func)
        if self._set_decl_uses_clean_callable_storage(
            stmt,
            self._clean_callable_param_names(current_func),
            clean_callable_set_names,
        ):
            return self._function_signature_supports_no_unwind_container_fast_path(current_func)
        if self._type_contains_explicit_dynamic_exception_abi(typ):
            return False
        return self._function_allows_owned_runtime_container_fast_path(current_func)

    def _local_exact_class_value_decl_supports_zero_cost_fast_path(
        self,
        stmt: HirVarDecl,
        typ: HirType | None,
    ) -> bool:
        typ = self._canonical_type(typ)
        if not isinstance(typ, HirUnresolvedType):
            return False
        cls = getattr(self, "_classes", {}).get(typ.name)
        if cls is None:
            return False
        if not self._class_fields_support_zero_cost_fast_path(cls):
            return False
        initializer = getattr(stmt, "initializer", None)
        if initializer is None:
            return True
        if not isinstance(initializer, HirCall) or not isinstance(initializer.callee, HirNameRef):
            return False
        target = initializer.callee.resolved_def
        if isinstance(target, HirVarDecl):
            target = getattr(target, "_class_alias", None)
        return isinstance(target, HirClass) and target.name == cls.name

    def _function_allows_owned_runtime_container_fast_path(self, func: HirFunction) -> bool:
        return self._function_allows_owned_runtime_container_fast_path_closure(func, set())

    def _function_allows_owned_runtime_container_fast_path_closure(
        self,
        func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if id(func) in visiting:
            return True
        visiting.add(id(func))
        try:
            return self._function_allows_owned_runtime_container_fast_path_body(func, visiting)
        finally:
            visiting.remove(id(func))

    def _function_allows_owned_runtime_container_fast_path_body(
        self,
        func: HirFunction,
        visiting: set[int],
    ) -> bool:
        if not self._function_signature_supports_no_unwind_container_fast_path(func):
            return False
        clean_context = self._zero_cost_support_clean_context_from_function(func)
        return self._owned_runtime_container_body_allows_fast_path(func.body, func, visiting, clean_context)

    def _owned_runtime_container_body_allows_fast_path(
        self,
        body,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        for stmt in body:
            if not self._owned_runtime_container_stmt_allows_fast_path(stmt, func, visiting, clean_context):
                return False
            if not self._function_support_stmt_can_fallthrough(stmt):
                return True
        return True

    def _owned_runtime_container_stmt_allows_fast_path(
        self,
        stmt,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if isinstance(stmt, HirTry):
            return self._try_supports_zero_cost_fast_path(
                stmt,
                current_func=func,
                visiting=visiting,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
                clean_callable_tuple_iterator_names=clean_context["callable_tuple_iterator"],
                clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
            )
        if isinstance(stmt, HirRaise):
            return self._raise_supports_zero_cost_fast_path(stmt, visiting)
        if isinstance(stmt, HirIf):
            return self._owned_runtime_container_if_allows_fast_path(stmt, func, visiting, clean_context)
        if isinstance(stmt, HirMatch):
            return self._owned_runtime_container_match_allows_fast_path(stmt, func, visiting, clean_context)
        if isinstance(stmt, HirWhile):
            if not self._owned_runtime_container_stmt_expressions_allow_fast_path(stmt, func, visiting, clean_context):
                return False
            body_context = self._copy_zero_cost_support_clean_context(clean_context)
            return self._owned_runtime_container_body_allows_fast_path(stmt.body, func, visiting, body_context)
        if isinstance(stmt, HirFor):
            if not self._owned_runtime_container_stmt_expressions_allow_fast_path(stmt, func, visiting, clean_context):
                return False
            body_context = self._copy_zero_cost_support_clean_context(clean_context)
            self._update_zero_cost_support_context_from_for_targets(stmt, body_context)
            return self._owned_runtime_container_body_allows_fast_path(stmt.body, func, visiting, body_context)
        if isinstance(stmt, (HirFunction, HirTypeAlias)):
            return True
        if isinstance(stmt, HirVarDecl) and not self._owned_runtime_container_var_decl_allows_fast_path(
            stmt,
            func,
            clean_context,
        ):
            return False
        self._update_zero_cost_support_context_from_linear_stmt(stmt, func, clean_context)
        return self._owned_runtime_container_stmt_expressions_allow_fast_path(stmt, func, visiting, clean_context)

    def _owned_runtime_container_if_allows_fast_path(
        self,
        stmt: HirIf,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not self._owned_runtime_container_stmt_expressions_allow_fast_path(stmt, func, visiting, clean_context):
            return False
        incoming = self._copy_zero_cost_support_clean_context(clean_context)
        fallthrough_contexts: list[dict[str, set[str]]] = []
        branch_bodies = [stmt.then_body, *(body for _cond, body in stmt.elif_clauses)]
        for body in branch_bodies:
            branch_context = self._copy_zero_cost_support_clean_context(incoming)
            if not self._owned_runtime_container_body_allows_fast_path(body, func, visiting, branch_context):
                return False
            if self._function_support_body_can_fallthrough(body):
                fallthrough_contexts.append(branch_context)
        if stmt.else_body:
            else_context = self._copy_zero_cost_support_clean_context(incoming)
            if not self._owned_runtime_container_body_allows_fast_path(stmt.else_body, func, visiting, else_context):
                return False
            if self._function_support_body_can_fallthrough(stmt.else_body):
                fallthrough_contexts.append(else_context)
        else:
            fallthrough_contexts.append(incoming)
        self._merge_zero_cost_support_clean_context(clean_context, fallthrough_contexts)
        return True

    def _owned_runtime_container_match_allows_fast_path(
        self,
        stmt: HirMatch,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        if not self._owned_runtime_container_stmt_expressions_allow_fast_path(stmt, func, visiting, clean_context):
            return False
        incoming = self._copy_zero_cost_support_clean_context(clean_context)
        fallthrough_contexts: list[dict[str, set[str]]] = []
        has_unguarded_wildcard = False
        for case in stmt.cases:
            case_context = self._copy_zero_cost_support_clean_context(incoming)
            if not self._owned_runtime_container_body_allows_fast_path(case.body, func, visiting, case_context):
                return False
            if self._function_support_body_can_fallthrough(case.body):
                fallthrough_contexts.append(case_context)
            if case.kind == "wildcard" and case.guard is None:
                has_unguarded_wildcard = True
        if not has_unguarded_wildcard:
            fallthrough_contexts.append(incoming)
        self._merge_zero_cost_support_clean_context(clean_context, fallthrough_contexts)
        return True

    def _owned_runtime_container_var_decl_allows_fast_path(
        self,
        stmt: HirVarDecl,
        func: HirFunction,
        clean_context: dict[str, set[str]],
    ) -> bool:
        typ = stmt.type_annotation or stmt.resolved_type
        canonical_type = self._canonical_type(typ)
        if (
            isinstance(canonical_type, (HirListType, HirDictType, HirSetType))
            and self._type_contains_explicit_dynamic_exception_abi(canonical_type)
            and not self._list_decl_uses_clean_callable_storage(
                stmt,
                clean_context["callable"],
                clean_context["callable_list"],
                clean_context["callable_tuple"],
            )
            and not self._dict_decl_uses_clean_callable_storage(
                stmt,
                clean_context["callable"],
                clean_list_names=clean_context["callable_list"],
                clean_dict_names=clean_context["callable_dict"],
                clean_tuple_names=clean_context["callable_tuple"],
            )
            and not self._set_decl_uses_clean_callable_storage(
                stmt,
                clean_context["callable"],
                clean_context["callable_set"],
            )
            and not self._type_is_top_level_vref_list(canonical_type)
            and not self._type_is_top_level_vref_dict_value(canonical_type)
            and not self._type_is_clean_vref_storage_container(canonical_type)
        ):
            return False
        if isinstance(canonical_type, (HirListType, HirDictType, HirSetType)):
            if self._type_is_top_level_callable_list(canonical_type):
                return self._list_decl_uses_clean_callable_storage(
                    stmt,
                    clean_context["callable"],
                    clean_context["callable_list"],
                    clean_context["callable_tuple"],
                )
            if self._type_is_top_level_callable_dict_value(canonical_type):
                return self._dict_decl_uses_clean_callable_storage(
                    stmt,
                    clean_context["callable"],
                    clean_list_names=clean_context["callable_list"],
                    clean_dict_names=clean_context["callable_dict"],
                    clean_tuple_names=clean_context["callable_tuple"],
                )
            if self._type_is_top_level_callable_set(canonical_type):
                return self._set_decl_uses_clean_callable_storage(
                    stmt,
                    clean_context["callable"],
                    clean_context["callable_set"],
                )
            return True
        if self._type_supports_zero_cost_fast_path(typ):
            return True
        if self._tuple_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable"],
            clean_context["callable_tuple"],
        ):
            return True
        if self._dict_view_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_dict"],
            clean_context["callable_dict_view_iterator"],
        ):
            return True
        if self._list_iterator_decl_uses_clean_callable_storage(
            stmt,
            clean_context["callable_list"],
            clean_context["callable_list_iterator"],
            clean_context["callable_dict"],
            clean_context["callable_tuple"],
        ):
            return True
        if self._list_iterator_decl_uses_clean_vref_storage(stmt, clean_context["vref_list_iterator"]):
            return True
        if self._dict_view_iterator_decl_uses_clean_vref_storage(stmt, clean_context["vref_dict_view_iterator"]):
            return True
        return isinstance(canonical_type, HirFuncType) and self._expr_is_clean_callable_value_or_storage_element(
            stmt.initializer,
            clean_callable_names=clean_context["callable"],
            clean_callable_list_names=clean_context["callable_list"],
            clean_callable_dict_names=clean_context["callable_dict"],
            clean_callable_tuple_names=clean_context["callable_tuple"],
            clean_callable_array_names=clean_context["callable_array"],
        )

    def _owned_runtime_container_stmt_expressions_allow_fast_path(
        self,
        stmt,
        func: HirFunction,
        visiting: set[int],
        clean_context: dict[str, set[str]],
    ) -> bool:
        for expr in self._stmt_expressions(stmt):
            if self._expr_uses_dynamic_exception_abi_call(
                expr,
                current_func=func,
                clean_callable_names=clean_context["callable"],
                clean_callable_list_names=clean_context["callable_list"],
                clean_callable_dict_names=clean_context["callable_dict"],
                clean_callable_set_names=clean_context["callable_set"],
                clean_callable_tuple_names=clean_context["callable_tuple"],
                clean_callable_list_iterator_names=clean_context["callable_list_iterator"],
                clean_callable_tuple_iterator_names=clean_context["callable_tuple_iterator"],
                clean_callable_dict_view_iterator_names=clean_context["callable_dict_view_iterator"],
                legacy_callable_boundary_names=clean_context["legacy_callable_boundary"],
                allow_clean_vref_dispatch=True,
            ):
                return False
            for node in self._walk_expressions(expr):
                if isinstance(node, HirNewExpr):
                    elem_ctor = getattr(node, "resolved_elem_ctor", None)
                    if (
                        isinstance(elem_ctor, HirFunction)
                        and elem_ctor is not func
                        and not self._function_allows_owned_runtime_container_fast_path_closure(elem_ctor, visiting)
                    ):
                        return False
                if isinstance(node, HirCall):
                    if self._vref_dynamic_call_can_use_clean_abi(node):
                        continue
                    for resolved in self._call_target_functions(node):
                        if (
                            resolved is not func
                            and not self._function_allows_owned_runtime_container_fast_path_closure(resolved, visiting)
                        ):
                            return False
        return True

    def _function_signature_supports_no_unwind_container_fast_path(self, func: HirFunction) -> bool:
        if getattr(func, "_builtin_module", None):
            return True
        if self._lowered_function_name(func) in getattr(self, "_runtime_vref_method_names", set()):
            return False
        owner_class_name = getattr(func, "_owner_class_name", None)
        if (
            owner_class_name is not None
            and self._method_binds_receiver(func)
            and not self._method_owner_supports_zero_cost_fast_path(func, owner_class_name)
        ):
            return False
        if (
            self._is_generic_function_template(func)
            or not self._captured_values_support_zero_cost_fast_path(func, allow_by_ref=True)
            or not self._function_decorators_support_zero_cost_fast_path(func)
        ):
            return False
        if self._is_varargs_template(func) or self._is_kwargs_template(func):
            return False
        for param in func.params:
            param_type = param.type_annotation or getattr(param, "resolved_type", None)
            if (
                not self._type_supports_zero_cost_fast_path(param_type)
                and not self._type_can_use_clean_callable_storage_context(param_type)
                and not self._type_is_top_level_callable_list(param_type)
                and not self._type_is_top_level_callable_dict_value(param_type)
                and not self._type_is_top_level_callable_set(param_type)
                and not self._type_is_top_level_callable_tuple(param_type)
                and not self._type_is_top_level_callable_array(param_type)
                and not self._type_is_top_level_vref_list(param_type)
                and not self._type_is_top_level_vref_dict_value(param_type)
                and not self._type_is_top_level_vref_tuple(param_type)
                and not self._type_is_clean_vref_storage_container(param_type)
            ):
                return False
        return (
            self._type_supports_zero_cost_fast_path(func.return_type)
            or self._type_can_use_clean_callable_storage_context(func.return_type)
            or self._function_returns_clean_callable_list_value(func)
            or self._function_returns_clean_callable_dict_value(func)
            or self._function_returns_clean_callable_set_value(func)
            or self._function_returns_clean_callable_tuple_value(func)
            or self._function_returns_clean_callable_array_value(func)
            or self._type_is_top_level_vref_list(func.return_type)
            or self._type_is_top_level_vref_dict_value(func.return_type)
            or self._type_is_top_level_vref_tuple(func.return_type)
            or self._type_is_clean_vref_storage_container(func.return_type)
        )

    def _stmt_calls_explicit_exception_abi_function(
        self,
        stmt,
        current_func: HirFunction,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if self._assign_stmt_calls_unbridgeable_explicit_exception_abi_function(stmt):
            return True
        if self._setitem_stmt_calls_unbridgeable_explicit_exception_abi_function(stmt):
            return True
        for expr in self._stmt_expressions(stmt):
            if self._expr_calls_explicit_exception_abi_function(
                expr,
                current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            ):
                return True
        return False

    def _assign_stmt_calls_unbridgeable_explicit_exception_abi_function(self, stmt) -> bool:
        if not isinstance(stmt, HirAssign):
            return False
        assign_func = getattr(stmt, "_assign_func", None)
        return self._static_function_uses_unbridgeable_explicit_exception_abi(assign_func)

    def _setitem_stmt_calls_unbridgeable_explicit_exception_abi_function(self, stmt) -> bool:
        if not isinstance(stmt, HirAssign):
            return False
        for target in self._assignment_targets_with_resolved_setitem(getattr(stmt, "target", None)):
            setitem = getattr(target, "resolved_setitem", None)
            if self._static_function_uses_unbridgeable_explicit_exception_abi(setitem):
                return True
        return False

    def _assignment_targets_with_resolved_setitem(self, target):
        if isinstance(target, HirTupleLiteral):
            for element in target.elements:
                yield from self._assignment_targets_with_resolved_setitem(element)
            return
        if getattr(target, "resolved_setitem", None) is not None:
            yield target

    def _stmt_uses_vref_dynamic_method_call(self, stmt) -> bool:
        for expr in self._stmt_expressions(stmt):
            if self._expr_uses_vref_dynamic_method_call(expr):
                return True
        return False

    def _stmt_uses_dynamic_exception_abi_call(
        self,
        stmt,
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
        allow_clean_vref_dispatch: bool = False,
    ) -> bool:
        for expr in self._stmt_expressions(stmt):
            if self._expr_uses_dynamic_exception_abi_call(
                expr,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
                allow_clean_vref_dispatch=allow_clean_vref_dispatch,
            ):
                return True
        return False

    def _clean_callable_targets_from_dict_view_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
    ) -> set[str]:
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirCall)
            and isinstance(iterable.args[0].callee, HirAttr)
            and iterable.args[0].callee.name == "values"
            and self._expr_is_clean_callable_dict_value(
                iterable.args[0].callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 2
        ):
            return {stmt.targets[1]}
        if not (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirAttr)
            and iterable.callee.name in {"values", "items"}
            and self._expr_is_clean_callable_dict_value(
                iterable.callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
        ):
            return set()
        if iterable.callee.name == "values" and len(stmt.targets) == 1:
            return {stmt.targets[0]}
        if iterable.callee.name == "items" and len(stmt.targets) == 2:
            return {stmt.targets[1]}
        return set()

    def _clean_callable_list_targets_from_dict_view_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
    ) -> set[str]:
        iterable = getattr(stmt, "iterable", None)
        if not (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirAttr)
            and iterable.callee.name in {"values", "items"}
            and self._expr_is_clean_callable_dict_value(
                iterable.callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
        ):
            return set()
        target_index = None
        if iterable.callee.name == "values" and len(stmt.targets) == 1:
            target_index = 0
        elif iterable.callee.name == "items" and len(stmt.targets) == 2:
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_list(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_dict_targets_from_dict_view_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
    ) -> set[str]:
        iterable = getattr(stmt, "iterable", None)
        if not (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirAttr)
            and iterable.callee.name in {"values", "items"}
            and self._expr_is_clean_callable_dict_value(
                iterable.callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
        ):
            return set()
        target_index = None
        if iterable.callee.name == "values" and len(stmt.targets) == 1:
            target_index = 0
        elif iterable.callee.name == "items" and len(stmt.targets) == 2:
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_dict_value(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_tuple_targets_from_dict_items_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirAttr)
            and iterable.callee.name == "items"
            and self._expr_is_clean_callable_dict_value(
                iterable.callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirCall)
            and isinstance(iterable.args[0].callee, HirAttr)
            and iterable.args[0].callee.name == "items"
            and self._expr_is_clean_callable_dict_value(
                iterable.args[0].callee.obj,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = self._canonical_type(getattr(target_decls[target_index], "resolved_type", None))
        if not isinstance(target_type, HirTupleType):
            return set()
        if len(target_type.elements) < 2 or not isinstance(self._canonical_type(target_type.elements[1]), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_targets_from_list_loop(
        self,
        stmt: HirFor,
        clean_callable_list_names: set[str] | None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            self._expr_is_clean_callable_list_value(
                iterable,
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "iter"
            and len(iterable.args) == 1
            and not iterable.kwargs
            and self._expr_is_clean_callable_list_value(
                iterable.args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_list_value(
                iterable.args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirCall)
            and isinstance(iterable.args[0].callee, HirNameRef)
            and iterable.args[0].callee.name == "iter"
            and len(iterable.args[0].args) == 1
            and not iterable.args[0].kwargs
            and self._expr_is_clean_callable_list_value(
                iterable.args[0].args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_list_targets_from_list_loop(
        self,
        stmt: HirFor,
        clean_callable_list_names: set[str] | None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            self._expr_is_clean_callable_list_value(
                iterable,
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "iter"
            and len(iterable.args) == 1
            and not iterable.kwargs
            and self._expr_is_clean_callable_list_value(
                iterable.args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_list_value(
                iterable.args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirCall)
            and isinstance(iterable.args[0].callee, HirNameRef)
            and iterable.args[0].callee.name == "iter"
            and len(iterable.args[0].args) == 1
            and not iterable.args[0].kwargs
            and self._expr_is_clean_callable_list_value(
                iterable.args[0].args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_list(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_dict_targets_from_list_loop(
        self,
        stmt: HirFor,
        clean_callable_list_names: set[str] | None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            self._expr_is_clean_callable_list_value(
                iterable,
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "iter"
            and len(iterable.args) == 1
            and not iterable.kwargs
            and self._expr_is_clean_callable_list_value(
                iterable.args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_list_value(
                iterable.args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirCall)
            and isinstance(iterable.args[0].callee, HirNameRef)
            and iterable.args[0].callee.name == "iter"
            and len(iterable.args[0].args) == 1
            and not iterable.args[0].kwargs
            and self._expr_is_clean_callable_list_value(
                iterable.args[0].args[0],
                clean_list_names=clean_callable_list_names,
                clean_tuple_names=clean_callable_tuple_names,
                clean_dict_names=clean_callable_dict_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_dict_value(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_targets_from_set_loop(
        self,
        stmt: HirFor,
        clean_callable_set_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_set_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_set_names or set())
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_targets_from_array_loop(
        self,
        stmt: HirFor,
        clean_callable_array_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            self._expr_is_clean_callable_array_value(iterable, clean_array_names=clean_callable_array_names)
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "iter"
            and len(iterable.args) == 1
            and not iterable.kwargs
            and self._expr_is_clean_callable_array_value(
                iterable.args[0],
                clean_array_names=clean_callable_array_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_array_value(
                iterable.args[0],
                clean_array_names=clean_callable_array_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirCall)
            and isinstance(iterable.args[0].callee, HirNameRef)
            and iterable.args[0].callee.name == "iter"
            and len(iterable.args[0].args) == 1
            and not iterable.args[0].kwargs
            and self._expr_is_clean_callable_array_value(
                iterable.args[0].args[0],
                clean_array_names=clean_callable_array_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_targets_from_set_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_set_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_set_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_set_iterator_names or set())
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_targets_from_tuple_loop(
        self,
        stmt: HirFor,
        clean_callable_tuple_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_tuple_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_tuple_names or set())
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _list_iterator_decl_uses_clean_vref_storage(
        self,
        stmt: HirVarDecl,
        clean_vref_list_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_list_iterator_type(typ):
            return False
        value_type = self._canonical_type(self._list_iterator_value_type(typ))
        if not isinstance(value_type, HirVrefType) and not self._type_is_vref_tuple(value_type):
            return False
        return self._expr_is_clean_vref_list_iterator_value(
            stmt.initializer,
            clean_vref_list_iterator_names,
        )

    def _expr_is_clean_vref_list_iterator_value(
        self,
        expr: HirExpression | None,
        clean_vref_list_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_vref_list_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        return isinstance(source, HirNameRef) and self._type_is_top_level_vref_list(
            getattr(source, "resolved_type", None)
        )

    def _list_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_list_names: set[str] | None = None,
        clean_list_iterator_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_list_iterator_type(typ):
            return False
        value_type = self._canonical_type(self._list_iterator_value_type(typ))
        if not self._type_has_clean_callable_storage(value_type):
            return False
        return self._expr_is_clean_callable_list_iterator_value(
            stmt.initializer,
            clean_list_names,
            clean_list_iterator_names,
            clean_dict_names,
            clean_tuple_names,
        )

    def _set_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_set_names: set[str] | None = None,
        clean_set_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_set_iterator_type(typ):
            return False
        value_type = self._canonical_type(self._set_iterator_value_type(typ))
        if not self._type_has_clean_callable_storage(value_type):
            return False
        return self._expr_is_clean_callable_set_iterator_value(
            stmt.initializer,
            clean_set_names,
            clean_set_iterator_names,
        )

    def _expr_is_clean_callable_list_iterator_value(
        self,
        expr: HirExpression | None,
        clean_list_names: set[str] | None = None,
        clean_list_iterator_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_list_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        return self._expr_is_clean_callable_list_value(
            source,
            clean_list_names=clean_list_names,
            clean_tuple_names=clean_tuple_names,
            clean_dict_names=clean_dict_names,
        )

    def _expr_is_clean_callable_set_iterator_value(
        self,
        expr: HirExpression | None,
        clean_set_names: set[str] | None = None,
        clean_set_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_set_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        return self._expr_is_clean_callable_set_value(source, clean_set_names=clean_set_names)

    def _clean_callable_targets_from_list_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_list_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_list_targets_from_list_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_list_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_list(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_dict_targets_from_list_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_list_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and isinstance(iterable.args[0], HirNameRef)
            and iterable.args[0].name in (clean_callable_list_iterator_names or set())
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_dict_value(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _update_clean_callable_names_from_stmt(
        self,
        stmt,
        clean_callable_names: set[str],
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> None:
        target_name = None
        value = None
        if isinstance(stmt, HirVarDecl):
            target_name = stmt.name
            value = stmt.initializer
            target_type = stmt.type_annotation or getattr(stmt, "resolved_type", None)
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            target_name = stmt.target.name
            value = stmt.value
            target_type = getattr(stmt.target, "resolved_type", None)
        else:
            return
        if target_name is None:
            return
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            clean_callable_names.discard(target_name)
            return
        if self._expr_is_clean_callable_value_or_storage_element(
            value,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
        ):
            clean_callable_names.add(target_name)
        else:
            clean_callable_names.discard(target_name)

    def _update_clean_callable_context_from_stmt(
        self,
        stmt: HirStatement,
        clean_callable_names: set[str],
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> None:
        """按语句顺序更新当前路径的 clean callable storage 证明上下文。"""

        context = _CleanCallableContext(
            callable_names=clean_callable_names,
            list_names=clean_callable_list_names,
            dict_names=clean_callable_dict_names,
            set_names=clean_callable_set_names,
            tuple_names=clean_callable_tuple_names,
            array_names=clean_callable_array_names,
            list_iterator_names=clean_callable_list_iterator_names,
            set_iterator_names=clean_callable_set_iterator_names,
            tuple_iterator_names=clean_callable_tuple_iterator_names,
            array_iterator_names=clean_callable_array_iterator_names,
            dict_view_iterator_names=clean_callable_dict_view_iterator_names,
        )

        # 第一步：声明建立新绑定；赋值更新已解析出的目标 storage 类别。
        if isinstance(stmt, HirVarDecl):
            self._update_clean_callable_decl_context(stmt, context)
        elif isinstance(stmt, HirAssign) and isinstance(stmt.target, HirNameRef):
            self._update_clean_callable_assignment_context(stmt, context)

        # 第二步：容器上下文稳定后，再更新顶层 callable 名称。
        self._update_clean_callable_names_from_stmt(
            stmt,
            context.callable_names,
            clean_callable_list_names=context.list_names,
            clean_callable_dict_names=context.dict_names,
            clean_callable_tuple_names=context.tuple_names,
            clean_callable_array_names=context.array_names,
            clean_callable_list_iterator_names=context.list_iterator_names,
            clean_callable_tuple_iterator_names=context.tuple_iterator_names,
            clean_callable_dict_view_iterator_names=context.dict_view_iterator_names,
        )

    def _update_clean_callable_decl_context(
        self,
        stmt: HirVarDecl,
        context: _CleanCallableContext,
    ) -> None:
        """根据 initializer 更新变量声明产生的各类 storage 证明集合。"""

        if context.list_names is not None:
            if self._list_decl_uses_clean_callable_storage(
                stmt,
                context.callable_names,
                clean_list_names=context.list_names,
                clean_tuple_names=context.tuple_names,
                clean_dict_names=context.dict_names,
            ):
                context.list_names.add(stmt.name)
            else:
                context.list_names.discard(stmt.name)
        if context.dict_names is not None:
            if self._dict_decl_uses_clean_callable_storage(
                stmt,
                context.callable_names,
                clean_list_names=context.list_names,
                clean_dict_names=context.dict_names,
                clean_tuple_names=context.tuple_names,
            ):
                context.dict_names.add(stmt.name)
            else:
                context.dict_names.discard(stmt.name)
        if context.set_names is not None:
            if self._set_decl_uses_clean_callable_storage(
                stmt,
                context.callable_names,
                context.set_names,
            ):
                context.set_names.add(stmt.name)
            else:
                context.set_names.discard(stmt.name)
        if context.tuple_names is not None:
            if self._tuple_decl_uses_clean_callable_storage(
                stmt,
                context.callable_names,
                context.tuple_names,
                clean_list_names=context.list_names,
                clean_dict_names=context.dict_names,
            ):
                context.tuple_names.add(stmt.name)
            else:
                context.tuple_names.discard(stmt.name)
        if context.array_names is not None:
            if self._array_decl_uses_clean_callable_storage(
                stmt,
                context.callable_names,
                context.array_names,
            ):
                context.array_names.add(stmt.name)
            else:
                context.array_names.discard(stmt.name)
        if context.list_iterator_names is not None:
            if self._list_iterator_decl_uses_clean_callable_storage(
                stmt,
                context.list_names,
                context.list_iterator_names,
                context.dict_names,
                context.tuple_names,
            ):
                context.list_iterator_names.add(stmt.name)
            else:
                context.list_iterator_names.discard(stmt.name)
        if context.set_iterator_names is not None:
            if self._set_iterator_decl_uses_clean_callable_storage(
                stmt,
                context.set_names,
                context.set_iterator_names,
            ):
                context.set_iterator_names.add(stmt.name)
            else:
                context.set_iterator_names.discard(stmt.name)
        if context.tuple_iterator_names is not None:
            if self._tuple_iterator_decl_uses_clean_callable_storage(
                stmt,
                context.tuple_names,
                context.tuple_iterator_names,
            ):
                context.tuple_iterator_names.add(stmt.name)
            else:
                context.tuple_iterator_names.discard(stmt.name)
        if context.array_iterator_names is not None:
            if self._array_iterator_decl_uses_clean_callable_storage(
                stmt,
                context.array_names,
                context.array_iterator_names,
            ):
                context.array_iterator_names.add(stmt.name)
            else:
                context.array_iterator_names.discard(stmt.name)
        if context.dict_view_iterator_names is not None:
            if self._dict_view_iterator_decl_uses_clean_callable_storage(
                stmt,
                context.dict_names,
                context.dict_view_iterator_names,
            ):
                context.dict_view_iterator_names.add(stmt.name)
            else:
                context.dict_view_iterator_names.discard(stmt.name)

    def _update_clean_callable_assignment_context(
        self,
        stmt: HirAssign,
        context: _CleanCallableContext,
    ) -> None:
        """根据赋值 RHS 更新名称目标对应的 storage 证明集合。"""

        assert isinstance(stmt.target, HirNameRef)
        target_name = stmt.target.name
        target_type = self._canonical_type(
            self._runtime_callable_assignment_target_type(stmt.target, None)
        )
        if context.list_names is not None and isinstance(target_type, HirListType):
            if self._expr_is_clean_callable_list_value(
                stmt.value,
                context.callable_names,
                context.list_names,
                context.tuple_names,
                context.dict_names,
            ):
                context.list_names.add(target_name)
            else:
                context.list_names.discard(target_name)
        if context.dict_names is not None and isinstance(target_type, HirDictType):
            if self._expr_is_clean_callable_dict_value(
                stmt.value,
                context.callable_names,
                context.dict_names,
                context.tuple_names,
                context.list_names,
            ):
                context.dict_names.add(target_name)
            else:
                context.dict_names.discard(target_name)
        if context.set_names is not None and isinstance(target_type, HirSetType):
            if self._expr_is_clean_callable_set_value(
                stmt.value,
                context.callable_names,
                context.set_names,
            ):
                context.set_names.add(target_name)
            else:
                context.set_names.discard(target_name)
        if context.tuple_names is not None and isinstance(target_type, HirTupleType):
            if self._expr_is_clean_callable_tuple_value(
                stmt.value,
                context.callable_names,
                context.tuple_names,
                clean_list_names=context.list_names,
                clean_dict_names=context.dict_names,
            ):
                context.tuple_names.add(target_name)
            else:
                context.tuple_names.discard(target_name)
        if context.array_names is not None and isinstance(target_type, HirArrayType):
            if self._expr_is_clean_callable_array_value(
                stmt.value,
                context.callable_names,
                context.array_names,
            ):
                context.array_names.add(target_name)
            else:
                context.array_names.discard(target_name)
        if context.list_iterator_names is not None and self._is_list_iterator_type(target_type):
            if self._expr_is_clean_callable_list_iterator_value(
                stmt.value,
                context.list_names,
                context.list_iterator_names,
                context.dict_names,
                context.tuple_names,
            ):
                context.list_iterator_names.add(target_name)
            else:
                context.list_iterator_names.discard(target_name)
        if context.set_iterator_names is not None and self._is_set_iterator_type(target_type):
            if self._expr_is_clean_callable_set_iterator_value(
                stmt.value,
                context.set_names,
                context.set_iterator_names,
            ):
                context.set_iterator_names.add(target_name)
            else:
                context.set_iterator_names.discard(target_name)
        if context.tuple_iterator_names is not None and self._is_tuple_iterator_type(target_type):
            if self._expr_is_clean_callable_tuple_iterator_value(
                stmt.value,
                context.tuple_names,
                context.tuple_iterator_names,
            ):
                context.tuple_iterator_names.add(target_name)
            else:
                context.tuple_iterator_names.discard(target_name)
        if context.array_iterator_names is not None and self._is_array_iterator_type(target_type):
            if self._expr_is_clean_callable_array_iterator_value(
                stmt.value,
                context.array_names,
                context.array_iterator_names,
            ):
                context.array_iterator_names.add(target_name)
            else:
                context.array_iterator_names.discard(target_name)
        if (
            context.dict_view_iterator_names is not None
            and self._is_dict_view_iterator_type(target_type)
        ):
            if self._expr_is_clean_callable_dict_view_iterator_value(
                stmt.value,
                context.dict_names,
                context.dict_view_iterator_names,
            ):
                context.dict_view_iterator_names.add(target_name)
            else:
                context.dict_view_iterator_names.discard(target_name)

    def _dict_view_iterator_decl_uses_clean_vref_storage(
        self,
        stmt: HirVarDecl,
        clean_vref_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_dict_view_iterator_type(typ):
            return False
        value_type = self._canonical_type(self._dict_view_iterator_value_type(typ))
        if typ.name == "dict.values.iterator":
            if not isinstance(value_type, HirVrefType) and not self._type_is_vref_tuple(value_type):
                return False
        elif typ.name == "dict.items.iterator":
            if (
                not isinstance(value_type, HirTupleType)
                or len(value_type.elements) < 2
                or (
                    not isinstance(self._canonical_type(value_type.elements[1]), HirVrefType)
                    and not self._type_is_vref_tuple(value_type.elements[1])
                )
                or self._type_contains_explicit_dynamic_exception_abi(value_type.elements[0])
            ):
                return False
        else:
            return False
        return self._expr_is_clean_vref_dict_view_iterator_value(
            stmt.initializer,
            clean_vref_dict_view_iterator_names,
        )

    def _expr_is_clean_vref_dict_view_iterator_value(
        self,
        expr: HirExpression | None,
        clean_vref_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_vref_dict_view_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        if not (
            isinstance(source, HirCall)
            and isinstance(source.callee, HirAttr)
            and source.callee.name in {"values", "items"}
            and not source.args
            and not source.kwargs
            and isinstance(source.callee.obj, HirNameRef)
        ):
            return False
        source_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if source.callee.name == "values" and not (
            self._is_dict_view_iterator_type(source_type)
            and source_type.name == "dict.values.iterator"
        ):
            return False
        if source.callee.name == "items" and not (
            self._is_dict_view_iterator_type(source_type)
            and source_type.name == "dict.items.iterator"
        ):
            return False
        return self._type_is_top_level_vref_dict_value(getattr(source.callee.obj, "resolved_type", None))

    def _tuple_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_tuple_names: set[str] | None = None,
        clean_tuple_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_tuple_iterator_type(typ):
            return False
        if not self._type_has_clean_callable_storage(self._tuple_iterator_value_type(typ)):
            return False
        return self._expr_is_clean_callable_tuple_iterator_value(
            stmt.initializer,
            clean_tuple_names,
            clean_tuple_iterator_names,
        )

    def _expr_is_clean_callable_tuple_iterator_value(
        self,
        expr: HirExpression | None,
        clean_tuple_names: set[str] | None = None,
        clean_tuple_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_tuple_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        if isinstance(source, HirNameRef):
            return source.name in (clean_tuple_names or set())
        return self._expr_is_clean_callable_tuple_value(source, clean_tuple_names=clean_tuple_names)

    def _array_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_array_names: set[str] | None = None,
        clean_array_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_array_iterator_type(typ):
            return False
        value_type = self._canonical_type(self._array_iterator_value_type(typ))
        if not self._type_has_clean_callable_storage(value_type):
            return False
        return self._expr_is_clean_callable_array_iterator_value(
            stmt.initializer,
            clean_array_names,
            clean_array_iterator_names,
        )

    def _expr_is_clean_callable_array_iterator_value(
        self,
        expr: HirExpression | None,
        clean_array_names: set[str] | None = None,
        clean_array_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_array_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        if isinstance(source, HirNameRef):
            return source.name in (clean_array_names or set())
        return self._expr_is_clean_callable_array_value(source, clean_array_names=clean_array_names)

    def _clean_callable_targets_from_tuple_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_tuple_names: set[str] | None,
        clean_callable_tuple_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_tuple_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            self._expr_is_clean_callable_tuple_iterator_value(
                iterable,
                clean_tuple_names=clean_callable_tuple_names,
                clean_tuple_iterator_names=clean_callable_tuple_iterator_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_tuple_iterator_value(
                iterable.args[0],
                clean_tuple_names=clean_callable_tuple_names,
                clean_tuple_iterator_names=clean_callable_tuple_iterator_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_targets_from_array_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_array_names: set[str] | None,
        clean_callable_array_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_array_iterator_names or set())
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            self._expr_is_clean_callable_array_iterator_value(
                iterable,
                clean_array_names=clean_callable_array_names,
                clean_array_iterator_names=clean_callable_array_iterator_names,
            )
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_array_iterator_value(
                iterable.args[0],
                clean_array_names=clean_callable_array_names,
                clean_array_iterator_names=clean_callable_array_iterator_names,
            )
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _dict_view_iterator_decl_uses_clean_callable_storage(
        self,
        stmt: HirVarDecl,
        clean_dict_names: set[str] | None = None,
        clean_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        typ = self._canonical_type(stmt.type_annotation or getattr(stmt, "resolved_type", None))
        if not self._is_dict_view_iterator_type(typ):
            return False
        if typ.name == "dict.values.iterator":
            value_type = self._canonical_type(self._dict_view_iterator_value_type(typ))
            if not self._type_has_clean_callable_storage(value_type):
                return False
        elif typ.name == "dict.items.iterator":
            value_type = self._canonical_type(self._dict_view_iterator_value_type(typ))
            if not self._type_has_clean_callable_storage(value_type):
                return False
        else:
            return False
        return self._expr_is_clean_callable_dict_view_iterator_value(
            stmt.initializer,
            clean_dict_names,
            clean_dict_view_iterator_names,
        )

    def _expr_is_clean_callable_dict_view_iterator_value(
        self,
        expr: HirExpression | None,
        clean_dict_names: set[str] | None = None,
        clean_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_dict_view_iterator_names or set())
        if not (
            isinstance(expr, HirCall)
            and isinstance(expr.callee, HirNameRef)
            and expr.callee.name == "iter"
            and len(expr.args) == 1
            and not expr.kwargs
        ):
            return False
        source = expr.args[0]
        return (
            isinstance(source, HirCall)
            and isinstance(source.callee, HirAttr)
            and source.callee.name in {"values", "items"}
            and not source.args
            and not source.kwargs
            and self._expr_is_clean_callable_dict_value(
                source.callee.obj,
                clean_dict_names=clean_dict_names,
            )
        )

    def _clean_callable_targets_from_dict_view_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        iterable_type = self._canonical_type(getattr(iterable, "resolved_type", None))
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_dict_view_iterator_value(
                iterable.args[0],
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and len(stmt.targets) == 2
        ):
            source_type = self._canonical_type(getattr(iterable.args[0], "resolved_type", None))
            if self._is_dict_view_iterator_type(source_type) and source_type.name == "dict.values.iterator":
                target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not isinstance(self._canonical_type(target_type), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_list_targets_from_dict_view_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        iterable_type = self._canonical_type(getattr(iterable, "resolved_type", None))
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_list(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_dict_targets_from_dict_view_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        iterable_type = self._canonical_type(getattr(iterable, "resolved_type", None))
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.values.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 2
        ):
            target_index = 1
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 2
        ):
            target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = getattr(target_decls[target_index], "resolved_type", None)
        if not self._type_is_top_level_callable_dict_value(target_type):
            return set()
        return {stmt.targets[target_index]}

    def _clean_callable_tuple_targets_from_dict_items_iterator_loop(
        self,
        stmt: HirFor,
        clean_callable_dict_names: set[str] | None,
        clean_callable_dict_view_iterator_names: set[str] | None,
    ) -> set[str]:
        target_index = None
        iterable = getattr(stmt, "iterable", None)
        iterable_type = self._canonical_type(getattr(iterable, "resolved_type", None))
        if (
            isinstance(iterable, HirNameRef)
            and iterable.name in (clean_callable_dict_view_iterator_names or set())
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            self._expr_is_clean_callable_dict_view_iterator_value(
                iterable,
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and self._is_dict_view_iterator_type(iterable_type)
            and iterable_type.name == "dict.items.iterator"
            and len(stmt.targets) == 1
        ):
            target_index = 0
        elif (
            isinstance(iterable, HirCall)
            and isinstance(iterable.callee, HirNameRef)
            and iterable.callee.name == "enumerate"
            and len(iterable.args) == 1
            and self._expr_is_clean_callable_dict_view_iterator_value(
                iterable.args[0],
                clean_dict_names=clean_callable_dict_names,
                clean_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            )
            and len(stmt.targets) == 2
        ):
            source_type = self._canonical_type(getattr(iterable.args[0], "resolved_type", None))
            if self._is_dict_view_iterator_type(source_type) and source_type.name == "dict.items.iterator":
                target_index = 1
        if target_index is None:
            return set()
        target_decls = getattr(stmt, "_target_decls", None) or []
        if target_index >= len(target_decls):
            return set()
        target_type = self._canonical_type(getattr(target_decls[target_index], "resolved_type", None))
        if not isinstance(target_type, HirTupleType):
            return set()
        if len(target_type.elements) < 2 or not isinstance(self._canonical_type(target_type.elements[1]), HirFuncType):
            return set()
        return {stmt.targets[target_index]}

    def _expr_uses_dynamic_exception_abi_call(
        self,
        expr: HirExpression,
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
        allow_clean_vref_dispatch: bool = False,
    ) -> bool:
        return (
            self._expr_uses_vref_dynamic_method_call(
                expr,
                allow_clean_dispatch=allow_clean_vref_dispatch,
            )
            or self._expr_uses_runtime_callable_call(
                expr,
                current_func=current_func,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                legacy_callable_boundary_names=legacy_callable_boundary_names,
            )
        )

    def _expr_uses_vref_dynamic_method_call(
        self,
        expr: HirExpression,
        *,
        allow_clean_dispatch: bool = False,
    ) -> bool:
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            callee = getattr(node, "callee", None)
            if not isinstance(callee, HirAttr):
                continue
            receiver_expr = self._effective_vref_receiver_expr(callee.obj)
            if receiver_expr is callee.obj and isinstance(callee.obj, HirGenericClassTypeObjectExpr):
                continue
            receiver_type = self._canonical_type(getattr(receiver_expr, "resolved_type", None))
            if isinstance(receiver_type, HirVrefType):
                if allow_clean_dispatch and self._vref_dynamic_call_can_use_clean_abi(node):
                    continue
                return True
        return False

    def _vref_dynamic_call_can_use_clean_abi(self, call: HirCall) -> bool:
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirAttr):
            return False
        interface_method = getattr(call, "resolved_func", None)
        if not isinstance(interface_method, HirFunction):
            return False
        receiver_expr = self._effective_vref_receiver_expr(callee.obj)
        if receiver_expr is callee.obj and isinstance(callee.obj, HirGenericClassTypeObjectExpr):
            return False
        receiver_type = self._canonical_type(getattr(receiver_expr, "resolved_type", None))
        if isinstance(receiver_type, HirVrefType):
            if self._vref_receiver_is_type_object_owned_result_view(receiver_expr):
                return True
            if self._vref_receiver_expr_can_use_clean_abi(receiver_expr):
                return True
        if not isinstance(callee.obj, HirVrefExpr):
            return False
        if (
            self._expr_creates_cleanup_temporary(callee.obj.target)
            and not self._vref_expr_cleanup_temporary_can_use_clean_abi(callee.obj.target)
        ):
            return False
        actual_cls = self._vref_expr_actual_class(callee.obj)
        if actual_cls is None:
            return False
        actual_method = self._vref_runtime_class_actual_method(actual_cls, interface_method)
        if isinstance(actual_method, HirFunction):
            return True
        # The vtable builder emits clean unimplemented stubs for soft interface
        # mismatches/default misses, so callers can still use the clean slot.
        return True

    def _vref_dynamic_call_actual_methods(self, call: HirCall) -> list[HirFunction]:
        if not self._vref_dynamic_call_can_use_clean_abi(call):
            return []
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirAttr):
            return []
        interface_method = getattr(call, "resolved_func", None)
        if not isinstance(interface_method, HirFunction):
            return []
        receiver_expr = self._effective_vref_receiver_expr(callee.obj)
        if isinstance(callee.obj, HirVrefExpr):
            actual_cls = self._vref_expr_actual_class(callee.obj)
            actual = self._vref_runtime_class_actual_method(actual_cls, interface_method) if actual_cls is not None else None
            return [actual] if isinstance(actual, HirFunction) else []
        receiver_type = self._canonical_type(getattr(receiver_expr, "resolved_type", None))
        if not isinstance(receiver_type, HirVrefType):
            return []
        target_type = self._canonical_type(receiver_type.inner)
        if not isinstance(target_type, HirUnresolvedType):
            return []
        target_cls = self._vref_class_for_target_name(target_type.name)
        if target_cls is None:
            return []
        actuals: list[HirFunction] = []
        for cls in self._vref_runtime_classes_for_target(target_cls.name):
            actual = self._vref_runtime_class_actual_method(cls, interface_method)
            if isinstance(actual, HirFunction):
                actuals.append(actual)
        return actuals

    def _vref_expr_cleanup_temporary_can_use_clean_abi(self, expr: HirExpression) -> bool:
        if self._vref_expr_class_value_call_cleanup_temporary_can_use_clean_abi(expr):
            return True
        if self._expr_may_unwind_before_assignment_completes(expr, set()):
            return False
        return True

    def _vref_expr_class_value_call_cleanup_temporary_can_use_clean_abi(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirCall):
            return False
        callee = getattr(expr, "callee", None)
        if not isinstance(callee, HirNameRef):
            return False
        target = getattr(callee, "resolved_def", None)
        if isinstance(target, HirVarDecl):
            target = getattr(target, "_class_alias", None)
        if not isinstance(target, HirClass):
            return False
        if getattr(expr, "kw_unpack_args", None) or getattr(expr, "kwargs", None):
            return False
        if not self._class_value_storage_supports_zero_cost_fast_path(target):
            return False
        if self._new_receiver_class_value_requires_cleanup(getattr(expr, "resolved_type", None)):
            return False
        for arg in list(getattr(expr, "args", []) or []):
            if self._expr_creates_cleanup_temporary(arg):
                return False
            if self._expr_may_unwind_before_assignment_completes(arg, set()):
                return False
        targets = self._call_target_functions(expr)
        return all(self._function_supports_zero_cost_fast_path(resolved) for resolved in targets)

    def _effective_vref_receiver_expr(self, expr: HirExpression) -> HirExpression:
        if isinstance(expr, HirGenericClassTypeObjectExpr):
            fallback = getattr(expr, "_subscript_fallback", None)
            if isinstance(fallback, HirExpression):
                return fallback
        return expr

    def _vref_receiver_expr_can_use_clean_abi(self, expr: HirExpression) -> bool:
        if isinstance(expr, HirNameRef):
            return True
        if self._vref_receiver_is_type_object_owned_result_view(expr):
            return True
        if self._vref_receiver_is_direct_ref_deref(expr):
            return True
        if self._vref_receiver_is_clean_function_call_result(expr):
            return True
        if self._vref_receiver_is_list_element(expr):
            return True
        if self._vref_receiver_is_dict_value_element(expr):
            return True
        if self._vref_receiver_is_static_tuple_element(expr):
            return True
        if self._vref_receiver_is_dynamic_tuple_element(expr):
            return True
        if isinstance(expr, HirAttr):
            if self._vref_receiver_is_direct_ref_deref_path(expr.obj):
                return True
            if self._expr_creates_cleanup_temporary(expr.obj):
                return False
            return self._vref_receiver_expr_can_use_clean_abi(expr.obj)
        return False

    def _vref_receiver_index_expr_can_use_clean_abi(self, expr: HirExpression) -> bool:
        # Subscript lowering materializes owned receiver storage before lowering
        # the index/key expression, so a throwing helper call can use the normal
        # zero-cost cleanup landing. Index/key temporaries with their own
        # ownership are still kept out until their cleanup ordering is explicit.
        return not self._expr_creates_cleanup_temporary(expr)

    def _type_contains_clean_vref_receiver_storage(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if self._type_is_vref_like(typ) or self._type_is_vref_tuple(typ):
            return True
        if isinstance(typ, HirListType):
            return self._type_contains_clean_vref_receiver_storage(typ.inner)
        if isinstance(typ, HirDictType):
            return (
                not self._type_contains_explicit_dynamic_exception_abi(typ.key)
                and self._type_contains_clean_vref_receiver_storage(typ.value)
            )
        return False

    def _vref_receiver_storage_expr_can_use_clean_abi(self, expr: HirExpression) -> bool:
        expr = self._effective_vref_receiver_expr(expr)
        if not self._type_contains_clean_vref_receiver_storage(getattr(expr, "resolved_type", None)):
            return False
        if isinstance(expr, HirNameRef):
            return True
        if self._vref_receiver_owned_container_call_result_is_supported(expr):
            return True
        if self._vref_receiver_is_direct_ref_deref(expr):
            return True
        if isinstance(expr, HirSubscript):
            obj_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
            if isinstance(obj_type, HirListType):
                if not self._type_contains_clean_vref_receiver_storage(obj_type.inner):
                    return False
            elif isinstance(obj_type, HirDictType):
                if (
                    self._type_contains_explicit_dynamic_exception_abi(obj_type.key)
                    or not self._type_contains_clean_vref_receiver_storage(obj_type.value)
                ):
                    return False
            else:
                return False
            if (
                self._expr_creates_cleanup_temporary(expr.obj)
                and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
            ):
                return False
            if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
                return False
            return (
                isinstance(expr.obj, HirNameRef)
                or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
                or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
                or self._vref_receiver_is_direct_ref_deref(expr.obj)
                or self._vref_receiver_is_clean_function_call_result(expr.obj)
            )
        if isinstance(expr, HirAttr):
            if self._expr_creates_cleanup_temporary(expr.obj):
                return False
            return self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        return False

    def _vref_receiver_is_type_object_owned_result_view(self, expr: HirExpression) -> bool:
        return isinstance(expr, HirVrefExpr) and bool(getattr(expr, "_type_object_owned_result_vref", False))

    def _vref_receiver_is_static_tuple_element(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(expr.index, HirLiteral) or expr.index.kind != "int":
            return False
        if not self._type_is_vref_like(getattr(expr, "resolved_type", None)):
            return False
        tuple_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        if not isinstance(tuple_type, HirTupleType):
            return False
        index = int(expr.index.value)
        if index < 0 or index >= len(tuple_type.elements):
            return False
        if not self._type_is_vref_like(tuple_type.elements[index]):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            and not self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            or self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _vref_receiver_is_list_element(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not self._type_is_vref_like(getattr(expr, "resolved_type", None)):
            return False
        list_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        if not isinstance(list_type, HirListType) or not self._type_is_vref_like(list_type.inner):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_owned_container_call_result_is_supported(expr.obj)
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            or self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _vref_receiver_is_vref_tuple_list_element(self, expr: HirExpression) -> bool:
        expr = self._effective_vref_receiver_expr(expr)
        if not isinstance(expr, HirSubscript):
            return False
        if not self._type_is_vref_tuple(getattr(expr, "resolved_type", None)):
            return False
        list_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        if not isinstance(list_type, HirListType) or not self._type_is_vref_tuple(list_type.inner):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_owned_container_call_result_is_supported(expr.obj)
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_owned_container_call_result_is_supported(expr.obj)
            or self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            or self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _vref_receiver_is_vref_tuple_dict_value(self, expr: HirExpression) -> bool:
        expr = self._effective_vref_receiver_expr(expr)
        if not isinstance(expr, HirSubscript):
            return False
        if not self._type_is_vref_tuple(getattr(expr, "resolved_type", None)):
            return False
        dict_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        if not isinstance(dict_type, HirDictType) or not self._type_is_vref_tuple(dict_type.value):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(dict_type.key):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_owned_container_call_result_is_supported(expr.obj)
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_owned_container_call_result_is_supported(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _vref_receiver_is_dict_value_element(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not self._type_is_vref_like(getattr(expr, "resolved_type", None)):
            return False
        dict_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        if not isinstance(dict_type, HirDictType) or not self._type_is_vref_like(dict_type.value):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(dict_type.key):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_owned_container_call_result_is_supported(expr.obj)
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _vref_receiver_is_dynamic_tuple_element(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if isinstance(expr.index, HirLiteral) and expr.index.kind == "int":
            return False
        if not self._type_is_vref_like(getattr(expr, "resolved_type", None)):
            return False
        tuple_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        if not isinstance(tuple_type, HirTupleType):
            return False
        if not tuple_type.elements or not all(self._type_is_vref_like(element) for element in tuple_type.elements):
            return False
        if (
            self._expr_creates_cleanup_temporary(expr.obj)
            and not self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            and not self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            and not self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        ):
            return False
        if not self._vref_receiver_index_expr_can_use_clean_abi(expr.index):
            return False
        return (
            isinstance(expr.obj, HirNameRef)
            or self._vref_receiver_expr_can_use_clean_abi(expr.obj)
            or self._vref_receiver_is_direct_ref_deref(expr.obj)
            or self._vref_receiver_is_clean_function_call_result(expr.obj)
            or self._vref_receiver_is_vref_tuple_list_element(expr.obj)
            or self._vref_receiver_is_vref_tuple_dict_value(expr.obj)
            or self._vref_receiver_storage_expr_can_use_clean_abi(expr.obj)
        )

    def _type_is_vref_like(self, typ: HirType | None) -> bool:
        return isinstance(typ, HirVrefType) or isinstance(self._canonical_type(typ), HirVrefType)

    def _vref_receiver_owned_container_call_result_is_supported(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirCall):
            return False
        result_type = self._canonical_type(getattr(expr, "resolved_type", None))
        if isinstance(result_type, HirListType):
            supported_type = self._type_contains_clean_vref_receiver_storage(result_type.inner)
        elif isinstance(result_type, HirDictType):
            supported_type = (
                not self._type_contains_explicit_dynamic_exception_abi(result_type.key)
                and self._type_contains_clean_vref_receiver_storage(result_type.value)
            )
        else:
            supported_type = False
        if not supported_type:
            return False
        if getattr(expr, "kw_unpack_args", None) or getattr(expr, "_runtime_kwarg_sources", None):
            return False
        for arg in list(expr.args) + list((expr.kwargs or {}).values()):
            if self._vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(
                arg,
                allow_vref_storage_value=True,
            ):
                continue
            if self._expr_creates_cleanup_temporary(arg):
                return False
            if self._expr_may_unwind_before_assignment_completes(arg, set()):
                return False
        targets = self._call_target_functions(expr)
        return bool(targets) and all(self._function_supports_zero_cost_fast_path(resolved) for resolved in targets)

    def _vref_receiver_is_clean_function_call_result(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirCall):
            return False
        targets = self._call_target_functions(expr)
        if not targets:
            return False
        if getattr(expr, "kw_unpack_args", None):
            return False
        canonical_type = getattr(self, "_canonical_type", lambda typ: typ)
        type_needs_cleanup = getattr(self, "_type_needs_cleanup", lambda typ: False)
        result_type = canonical_type(getattr(expr, "resolved_type", None))
        if self._expr_creates_cleanup_temporary(expr):
            if type_needs_cleanup(result_type):
                return False
            callee = getattr(expr, "callee", None)
            if isinstance(callee, HirAttr):
                receiver = callee.obj
                if (
                    self._expr_creates_cleanup_temporary(receiver)
                    and not self._vref_receiver_expr_can_use_clean_abi(receiver)
                    and not self._vref_receiver_is_direct_ref_deref(receiver)
                    and not self._vref_receiver_is_clean_function_call_result(receiver)
                ):
                    return False
            elif self._expr_creates_cleanup_temporary(callee):
                return False
        if any(
            not self._vref_receiver_call_arg_can_use_clean_abi(arg)
            for arg in list(expr.args) + list((expr.kwargs or {}).values())
        ):
            return False
        return all(self._function_supports_zero_cost_fast_path(resolved) for resolved in targets)

    def _vref_receiver_call_arg_can_use_clean_abi(self, arg: HirExpression) -> bool:
        if not self._expr_creates_cleanup_temporary(arg):
            return True
        return self._vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(arg)

    def _vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(
        self,
        arg: HirExpression,
        *,
        allow_vref_storage_value: bool = False,
    ) -> bool:
        if self._type_needs_cleanup(getattr(arg, "resolved_type", None)):
            return False
        if not isinstance(arg, HirSubscript) or not isinstance(arg.obj, HirCall):
            return False
        if self._expr_creates_cleanup_temporary(arg.index):
            return False
        dict_type = self._canonical_type(getattr(arg.obj, "resolved_type", None))
        if not isinstance(dict_type, HirDictType):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(dict_type.key):
            return False
        if self._type_contains_explicit_dynamic_exception_abi(dict_type.value):
            if not allow_vref_storage_value:
                return False
            if not self._type_contains_clean_vref_receiver_storage(dict_type.value):
                return False
        targets = self._call_target_functions(arg.obj)
        return bool(targets) and all(self._function_supports_zero_cost_fast_path(resolved) for resolved in targets)

    def _vref_receiver_is_direct_ref_deref_path(self, expr: HirExpression) -> bool:
        if self._vref_receiver_is_direct_ref_deref(expr):
            return True
        if isinstance(expr, HirAttr):
            return self._vref_receiver_is_direct_ref_deref_path(expr.obj)
        return False

    def _vref_receiver_is_direct_ref_deref(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirCall) or expr.args or expr.kwargs or getattr(expr, "kw_unpack_args", None):
            return False
        callee_type = self._canonical_type(getattr(expr.callee, "resolved_type", None))
        if not isinstance(callee_type, (HirRefType, HirCrefType)):
            return False
        if isinstance(expr.callee, HirNameRef):
            return True
        if self._vref_receiver_is_clean_new_ref(expr.callee):
            return True
        if self._expr_creates_cleanup_temporary(expr.callee):
            return False
        return self._vref_receiver_is_clean_function_call_result(expr.callee)

    def _vref_receiver_is_clean_new_ref(self, expr: HirExpression) -> bool:
        if not isinstance(expr, HirNewExpr):
            return False
        if expr.placement is not None:
            return False
        if getattr(expr, "kw_unpack_args", None):
            return False
        target_type = self._canonical_type(expr.target_type)
        if isinstance(target_type, HirArrayType):
            return False
        ctor = getattr(expr, "resolved_ctor", None)
        if isinstance(ctor, HirFunction):
            if not self._function_supports_zero_cost_fast_path(ctor):
                return False
        args = list(expr.args) + list((expr.kwargs or {}).values())
        for arg in args:
            if self._vref_receiver_runtime_kwargs_subscript_arg_can_use_clean_abi(
                arg,
                allow_vref_storage_value=True,
            ):
                continue
            if self._expr_creates_cleanup_temporary(arg):
                return False
            if self._expr_may_unwind_before_assignment_completes(arg, set()):
                return False
        return True

    def _new_receiver_class_value_requires_cleanup(self, target_type: HirType) -> bool:
        target_type = self._canonical_type(target_type)
        if not isinstance(target_type, HirUnresolvedType):
            return self._type_needs_cleanup(target_type)
        cls = getattr(self, "_classes", {}).get(target_type.name)
        if cls is None:
            return self._type_needs_cleanup(target_type)
        if getattr(cls, "_method_defs", {}).get("__del__") is not None:
            return True
        fields = getattr(cls, "_field_types", {}) or getattr(cls, "_direct_field_types", {}) or {}
        return any(self._type_needs_cleanup(field_type) for field_type in fields.values())

    def _vref_expr_actual_class(self, expr: HirVrefExpr) -> HirClass | None:
        typ = getattr(expr.target, "resolved_type", None)
        typ = self._canonical_type(typ)
        if isinstance(typ, (HirRefType, HirCrefType)):
            typ = self._canonical_type(typ.inner)
        if isinstance(typ, HirConstType):
            typ = self._canonical_type(typ.inner)
        if isinstance(typ, HirUnresolvedType):
            return getattr(self, "_classes", {}).get(typ.name)
        return None

    def _find_vref_clean_actual_method(
        self,
        actual_cls: HirClass | None,
        interface_method: HirFunction,
    ) -> HirFunction | None:
        if actual_cls is None:
            return None
        source = interface_method.source_name or interface_method.name
        candidates: list[HirFunction] = []
        for current in class_linearization(actual_cls, self._classes):
            if current.scope is None:
                continue
            overloads = current.scope.overloads.get(source)
            if overloads is not None:
                candidates.extend(overloads.funcs)
        for candidate in reversed(candidates):
            if getattr(candidate, "is_ellipsis_body", False):
                continue
            if self._vref_method_accepts_interface_call(candidate, interface_method):
                return candidate
        return None

    def _vref_method_accepts_interface_call(
        self,
        candidate: HirFunction,
        interface_method: HirFunction,
    ) -> bool:
        if (candidate.source_name or candidate.name) != (interface_method.source_name or interface_method.name):
            return False
        actual_params = self._vref_method_value_params(candidate)
        interface_params = self._vref_method_value_params(interface_method)
        if len(interface_params) > len(actual_params):
            return False
        for actual, expected in zip(actual_params, interface_params):
            if not self._vref_param_type_matches(
                self._vref_param_declared_type(actual),
                self._vref_param_declared_type(expected),
            ):
                return False
        for actual in actual_params[len(interface_params):]:
            if actual.default is None:
                return False
        return True

    def _vref_method_value_params(self, method: HirFunction):
        if method.params and method.params[0].name == "self":
            return method.params[1:]
        return method.params

    def _vref_param_declared_type(self, param: HirParam):
        return param.type_annotation or getattr(param, "resolved_type", None)

    def _vref_param_type_matches(self, actual, expected) -> bool:
        if actual is None or expected is None:
            return actual is expected
        return repr(self._normalize_vref_type_for_key(actual)) == repr(self._normalize_vref_type_for_key(expected))

    def _normalize_vref_type_for_key(self, typ):
        if isinstance(typ, HirRefType):
            return HirRefType(self._normalize_vref_type_for_key(typ.inner))
        if isinstance(typ, HirCrefType):
            return HirCrefType(self._normalize_vref_type_for_key(typ.inner))
        if isinstance(typ, HirVrefType):
            return HirVrefType(self._normalize_vref_type_for_key(typ.inner))
        return typ

    def _expr_uses_runtime_callable_call(
        self,
        expr: HirExpression,
        *,
        current_func: HirFunction | None = None,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        for node in self._walk_expressions(expr):
            if not isinstance(node, HirCall):
                continue
            if self._call_target_functions(node):
                continue
            callee = getattr(node, "callee", None)
            callee_type = self._canonical_type(getattr(callee, "resolved_type", None))
            if isinstance(callee_type, HirFuncType):
                names = set(
                    self._clean_callable_param_names(current_func)
                    if clean_callable_names is None
                    else clean_callable_names
                )
                if (
                    self._expr_is_clean_callable_value(callee, names)
                    or self._expr_is_clean_callable_list_element(
                        callee,
                        clean_callable_list_names,
                        clean_dict_names=clean_callable_dict_names,
                        clean_tuple_names=clean_callable_tuple_names,
                    )
                    or self._expr_is_clean_callable_dict_element(
                        callee,
                        clean_callable_dict_names,
                        clean_list_names=clean_callable_list_names,
                        clean_tuple_names=clean_callable_tuple_names,
                    )
                    or self._expr_is_clean_callable_tuple_element(
                        callee,
                        clean_callable_tuple_names,
                        clean_callable_list_names=clean_callable_list_names,
                        clean_callable_dict_names=clean_callable_dict_names,
                    )
                    or self._expr_is_clean_callable_array_element(callee, clean_callable_array_names)
                ):
                    continue
                if self._expr_is_top_level_legacy_callable_boundary_value(callee, legacy_callable_boundary_names):
                    continue
                if self._expr_is_legacy_callable_storage_element(callee):
                    continue
                return True
        return False

    def _expr_is_legacy_callable_storage_element(self, expr: HirExpression | None) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        obj_type = self._canonical_type(getattr(expr.obj, "resolved_type", None))
        return self._type_contains_raw_dynamic_callable_storage(obj_type)

    def _type_contains_raw_dynamic_callable_storage(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if isinstance(typ, (HirFuncType, HirVrefType)):
            return True
        if isinstance(typ, HirConstType):
            return self._type_contains_raw_dynamic_callable_storage(typ.inner)
        if isinstance(typ, (HirRefType, HirCrefType, HirArrayType, HirListType, HirSetType)):
            return self._type_contains_raw_dynamic_callable_storage(typ.inner)
        if isinstance(typ, HirDictType):
            return (
                self._type_contains_raw_dynamic_callable_storage(typ.key)
                or self._type_contains_raw_dynamic_callable_storage(typ.value)
            )
        if isinstance(typ, HirTupleType):
            return any(self._type_contains_raw_dynamic_callable_storage(element) for element in typ.elements)
        if is_variant_family_type(typ):
            return any(self._type_contains_raw_dynamic_callable_storage(member) for member in typ.members)
        return False

    def _expr_is_top_level_legacy_callable_boundary_value(
        self,
        expr: HirExpression | None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirNameRef):
            return False
        if expr.name in (legacy_callable_boundary_names or set()):
            return True
        resolved = getattr(expr, "resolved_def", None)
        return isinstance(resolved, HirVarDecl) and self._expr_is_legacy_callable_boundary_source(
            getattr(resolved, "initializer", None)
        )

    def _expr_calls_explicit_exception_abi_function(
        self,
        expr,
        current_func: HirFunction,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> bool:
        for node in self._walk_expressions(expr):
            if (
                isinstance(node, HirBinOp)
                and self._sequence_protocol_expr_calls_unbridgeable_explicit_exception_abi_function(node)
            ):
                return True
            if (
                isinstance(node, HirBinOp)
                and self._operator_expr_calls_unbridgeable_explicit_exception_abi_function(node)
            ):
                return True
            if self._protocol_method_expr_calls_unbridgeable_explicit_exception_abi_function(node):
                return True
            if isinstance(node, HirNewExpr):
                elem_ctor = getattr(node, "resolved_elem_ctor", None)
                if self._static_function_uses_unbridgeable_explicit_exception_abi(elem_ctor):
                    return True
            if not isinstance(node, HirCall):
                continue
            callee = getattr(node, "callee", None)
            if (
                isinstance(callee, HirAttr)
                and isinstance(callee.obj, HirGenericClassTypeObjectExpr)
                and getattr(callee.obj, "_subscript_fallback", None) is None
            ):
                continue
            if self._vref_dynamic_call_can_use_clean_abi(node):
                continue
            if self._expr_call_is_clean_callable_iterator_construction(
                node,
                clean_callable_names=clean_callable_names,
                clean_callable_list_names=clean_callable_list_names,
                clean_callable_dict_names=clean_callable_dict_names,
                clean_callable_set_names=clean_callable_set_names,
                clean_callable_tuple_names=clean_callable_tuple_names,
                clean_callable_array_names=clean_callable_array_names,
                clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            ):
                continue
            if self._expr_is_top_level_legacy_callable_boundary_value(callee, legacy_callable_boundary_names):
                continue
            for resolved in self._call_target_functions(node):
                if not isinstance(resolved, HirFunction) or resolved is current_func:
                    continue
                if self._call_target_uses_unbridgeable_explicit_exception_abi(node, resolved):
                    return True
        return False

    def _sequence_protocol_expr_calls_unbridgeable_explicit_exception_abi_function(self, expr) -> bool:
        len_method = getattr(expr, "_sequence_len_func", None)
        getitem_method = getattr(expr, "_sequence_getitem_func", None)
        if len_method is None and getitem_method is None:
            return False
        receiver = getattr(expr, "_cref_membership_receiver", getattr(expr, "right", None))
        return not self._sequence_protocol_methods_support_zero_cost_fast_path(
            len_method,
            getitem_method,
        )

    def _operator_expr_calls_unbridgeable_explicit_exception_abi_function(self, expr) -> bool:
        resolved = getattr(expr, "resolved_func", None)
        return self._static_function_uses_unbridgeable_explicit_exception_abi(resolved)

    def _static_function_uses_unbridgeable_explicit_exception_abi(self, resolved) -> bool:
        return self._function_is_unsupported_exception_abi_boundary(resolved)

    def _call_target_uses_unbridgeable_explicit_exception_abi(
        self,
        call: HirCall,
        resolved,
    ) -> bool:
        return self._function_is_unsupported_exception_abi_boundary(resolved)

    def _protocol_method_expr_calls_unbridgeable_explicit_exception_abi_function(self, expr) -> bool:
        method = None
        receiver = None
        if isinstance(expr, HirSubscript):
            method = getattr(expr, "resolved_func", None)
            if method is None:
                return False
            receiver = getattr(expr, "obj", None)
        elif (
            isinstance(expr, HirCall)
            and isinstance(getattr(expr, "callee", None), HirNameRef)
            and expr.callee.name in {"len", "iter"}
            and getattr(expr, "resolved_func", None) is not None
        ):
            method = getattr(expr, "resolved_func", None)
            receiver = getattr(expr, "_cref_protocol_receiver", expr.args[0] if expr.args else None)
        else:
            return False
        return not self._sequence_protocol_method_supports_zero_cost_fast_path(method)

    def _call_has_runtime_kwargs_unpack(self, call: HirCall) -> bool:
        return bool(getattr(call, "_runtime_kwarg_sources", None) or getattr(call, "kw_unpack_args", None))

    def _expr_call_is_clean_callable_iterator_construction(
        self,
        call: HirCall,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
    ) -> bool:
        callee = getattr(call, "callee", None)
        if not (
            isinstance(callee, HirNameRef)
            and callee.name in {"iter", "enumerate"}
            and len(call.args) == 1
            and not call.kwargs
        ):
            return False
        source = call.args[0]
        if self._expr_is_clean_callable_list_value(
            source,
            clean_locals=clean_callable_names,
            clean_list_names=clean_callable_list_names,
            clean_tuple_names=clean_callable_tuple_names,
        ):
            return True
        if self._expr_is_clean_callable_tuple_value(
            source,
            clean_locals=clean_callable_names,
            clean_tuple_names=clean_callable_tuple_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
        ):
            return True
        if self._expr_is_clean_callable_set_value(
            source,
            clean_locals=clean_callable_names,
            clean_set_names=clean_callable_set_names,
        ):
            return True
        if self._expr_is_clean_callable_array_value(
            source,
            clean_locals=clean_callable_names,
            clean_array_names=clean_callable_array_names,
        ):
            return True
        if self._expr_is_clean_callable_list_iterator_value(
            source,
            clean_callable_list_names,
            clean_callable_list_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_set_iterator_value(
            source,
            clean_callable_set_names,
            clean_callable_set_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_tuple_iterator_value(
            source,
            clean_callable_tuple_names,
            clean_callable_tuple_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_array_iterator_value(
            source,
            clean_callable_array_names,
            clean_callable_array_iterator_names,
        ):
            return True
        if self._expr_is_clean_callable_dict_view_iterator_value(
            source,
            clean_callable_dict_names,
            clean_callable_dict_view_iterator_names,
        ):
            return True
        return (
            isinstance(source, HirCall)
            and isinstance(source.callee, HirAttr)
            and source.callee.name in {"values", "items"}
            and not source.args
            and not source.kwargs
            and self._expr_is_clean_callable_dict_value(
                source.callee.obj,
                clean_locals=clean_callable_names,
                clean_dict_names=clean_callable_dict_names,
                clean_tuple_names=clean_callable_tuple_names,
            )
        )

    def _stmt_expressions(self, stmt) -> list[HirExpression]:
        return [child for child in direct_hir_children(stmt) if isinstance(child, HirExpression)]

    def _walk_expressions(self, expr):
        stack = [expr]
        seen: set[int] = set()
        while stack:
            node = stack.pop()
            if not isinstance(node, HirExpression) or id(node) in seen:
                continue
            seen.add(id(node))
            yield node
            stack.extend(child for child in direct_hir_children(node) if isinstance(child, HirExpression))

    def _type_supports_zero_cost_fast_path(
        self,
        typ: HirType | None,
        *,
        allow_top_level_dynamic_data: bool = True,
    ) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return True
        if isinstance(typ, HirPrimitiveType):
            return True
        if isinstance(typ, HirUrefType):
            return True
        if isinstance(typ, HirFuncType):
            # A callable value can be passed through a clean zero-cost function
            # as top-level data. Runtime callable dispatch is supported only
            # where the scanner can prove a clean callable value or storage
            # source, so unresolved legacy storage remains an explicit boundary.
            return allow_top_level_dynamic_data
        if isinstance(typ, HirVrefType):
            # A vref value can be passed through a clean zero-cost function as
            # top-level data. Dynamic vref dispatch is supported for proven
            # clean slots; unknown or legacy wrapper storage stays outside the
            # clean fast path.
            return allow_top_level_dynamic_data
        if isinstance(typ, HirUnresolvedType):
            if typ.name == "slice":
                return True
            if self._is_list_iterator_type(typ):
                return self._type_supports_zero_cost_fast_path(self._list_iterator_value_type(typ))
            if self._is_set_iterator_type(typ):
                return self._type_supports_zero_cost_fast_path(self._set_iterator_value_type(typ))
            if self._is_array_iterator_type(typ):
                return self._type_supports_zero_cost_fast_path(self._array_iterator_value_type(typ))
            if self._is_tuple_iterator_type(typ):
                return self._type_supports_zero_cost_fast_path(self._tuple_iterator_value_type(typ))
            if self._is_dict_iterator_type(typ):
                return self._dict_runtime_storage_supports_zero_cost_fast_path(typ)
            if self._is_dict_view_type(typ):
                return self._dict_runtime_storage_supports_zero_cost_fast_path(typ)
            if self._is_dict_view_iterator_type(typ):
                return self._dict_runtime_storage_supports_zero_cost_fast_path(typ)
            if typ.name in getattr(self, "_classes", {}):
                return self._class_value_storage_supports_zero_cost_fast_path(self._classes[typ.name])
            return typ.name in {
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
            }
        if isinstance(typ, HirTypeObjectType):
            # Runtime type objects are lowered as stable type ids (i64). They do
            # not own class storage and should not inherit class-value cleanup or
            # dynamic-dispatch ABI restrictions from their inner type.
            return True
        if isinstance(typ, HirConstType):
            return self._type_supports_zero_cost_fast_path(
                typ.inner,
                allow_top_level_dynamic_data=allow_top_level_dynamic_data,
            )
        if isinstance(typ, (HirRefType, HirCrefType)):
            inner = self._canonical_type(typ.inner)
            if isinstance(inner, HirUnresolvedType) and inner.name in getattr(self, "_classes", {}):
                return self._class_ref_supports_zero_cost_fast_path(self._classes[inner.name])
            if allow_top_level_dynamic_data and self._type_contains_explicit_dynamic_exception_abi(typ.inner):
                # A top-level reference to callable/vref-bearing data is still
                # just address data. Actual runtime callable or vref dispatch
                # must still prove a clean source before it can use indirect
                # invoke; otherwise the call remains a legacy boundary.
                return True
            return not self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirArrayType):
            return self._runtime_container_element_supports_zero_cost_fast_path(typ.inner)
        if isinstance(typ, (HirListType, HirDictType, HirSetType)):
            if allow_top_level_dynamic_data and self._type_is_clean_vref_storage_container(typ):
                return True
            if allow_top_level_dynamic_data and (
                self._type_is_top_level_callable_list(typ)
                or self._type_is_top_level_callable_dict_value(typ)
            ):
                return True
            if allow_top_level_dynamic_data and self._type_contains_raw_dynamic_callable_storage(typ):
                return True
            return (
                allow_top_level_dynamic_data
                and self._runtime_container_signature_supports_zero_cost_fast_path(typ)
            )
        if isinstance(typ, HirTupleType):
            if allow_top_level_dynamic_data and self._type_is_top_level_callable_tuple(typ):
                return True
            if allow_top_level_dynamic_data and self._type_contains_raw_dynamic_callable_storage(typ):
                return True
            if allow_top_level_dynamic_data and all(
                self._runtime_container_element_supports_zero_cost_fast_path(element)
                for element in typ.elements
            ):
                return True
            return all(
                self._type_supports_zero_cost_fast_path(
                    element,
                    allow_top_level_dynamic_data=False,
                )
                for element in typ.elements
            )
        if is_variant_family_type(typ):
            return all(
                self._variant_member_supports_zero_cost_fast_path(
                    member,
                    allow_top_level_dynamic_data=allow_top_level_dynamic_data,
                )
                for member in typ.members
            )
        return False

    def _runtime_container_signature_supports_zero_cost_fast_path(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirListType):
            return self._runtime_container_element_supports_zero_cost_fast_path(typ.inner)
        if isinstance(typ, HirSetType):
            return self._runtime_container_element_supports_zero_cost_fast_path(typ.inner)
        if isinstance(typ, HirDictType):
            return (
                self._runtime_container_element_supports_zero_cost_fast_path(typ.key)
                and self._runtime_container_element_supports_zero_cost_fast_path(typ.value)
            )
        return False

    def _dict_runtime_storage_supports_zero_cost_fast_path(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        key = getattr(typ, "key", None)
        value = getattr(typ, "value", None)
        return (
            key is not None
            and value is not None
            and self._runtime_container_element_supports_zero_cost_fast_path(key)
            and self._runtime_container_element_supports_zero_cost_fast_path(value)
        )

    def _runtime_container_element_supports_zero_cost_fast_path(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if (
            self._type_is_top_level_callable_list(typ)
            or self._type_is_top_level_callable_tuple(typ)
            or self._type_is_top_level_callable_dict_value(typ)
        ):
            return True
        if self._type_contains_explicit_dynamic_exception_abi(typ):
            return False
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_classes", {}):
            return self._class_value_storage_supports_zero_cost_fast_path(self._classes[typ.name])
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_external_dependency_value_type_names", set()):
            return True
        if isinstance(typ, (HirListType, HirDictType, HirSetType)):
            return self._runtime_container_signature_supports_zero_cost_fast_path(typ)
        if isinstance(typ, HirArrayType):
            return self._runtime_container_element_supports_zero_cost_fast_path(typ.inner)
        if isinstance(typ, HirTupleType):
            return all(
                self._runtime_container_element_supports_zero_cost_fast_path(element)
                for element in typ.elements
            )
        if is_variant_family_type(typ):
            return all(
                self._runtime_container_element_supports_zero_cost_fast_path(member)
                for member in typ.members
            )
        if self._type_needs_cleanup(typ):
            return False
        return self._type_supports_zero_cost_fast_path(
            typ,
            allow_top_level_dynamic_data=False,
        )

    def _variant_member_supports_zero_cost_fast_path(
        self,
        typ: HirType,
        *,
        allow_top_level_dynamic_data: bool = False,
    ) -> bool:
        typ = self._canonical_type(typ)
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_classes", {}):
            return self._class_value_storage_supports_zero_cost_fast_path(self._classes[typ.name])
        return self._type_supports_zero_cost_fast_path(
            typ,
            allow_top_level_dynamic_data=allow_top_level_dynamic_data,
        )

    def _class_ref_supports_zero_cost_fast_path(self, cls: HirClass) -> bool:
        if self._exception_class_matches_builtin_base(cls.name):
            return True
        return True

    def _type_contains_explicit_dynamic_exception_abi(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if typ is None:
            return False
        if isinstance(typ, HirFuncType):
            return True
        if isinstance(typ, HirUrefType):
            return False
        if isinstance(typ, HirTypeObjectType):
            return False
        if (
            self._type_is_top_level_callable_list(typ)
            or self._type_is_top_level_callable_tuple(typ)
            or self._type_is_top_level_callable_dict_value(typ)
        ):
            return False
        if isinstance(typ, HirConstType):
            return self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, (HirRefType, HirCrefType)):
            return self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirArrayType):
            return self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirListType):
            return self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirDictType):
            return (
                self._type_contains_explicit_dynamic_exception_abi(typ.key)
                or self._type_contains_explicit_dynamic_exception_abi(typ.value)
            )
        if isinstance(typ, HirSetType):
            return self._type_contains_explicit_dynamic_exception_abi(typ.inner)
        if isinstance(typ, HirTupleType):
            return any(self._type_contains_explicit_dynamic_exception_abi(element) for element in typ.elements)
        if is_variant_family_type(typ):
            return any(self._type_contains_explicit_dynamic_exception_abi(member) for member in typ.members)
        if isinstance(typ, HirUnresolvedType):
            if self._is_list_iterator_type(typ):
                return self._type_contains_explicit_dynamic_exception_abi(self._list_iterator_value_type(typ))
            if self._is_set_iterator_type(typ):
                return self._type_contains_explicit_dynamic_exception_abi(self._set_iterator_value_type(typ))
            if self._is_array_iterator_type(typ):
                return self._type_contains_explicit_dynamic_exception_abi(self._array_iterator_value_type(typ))
            if self._is_tuple_iterator_type(typ):
                return self._type_contains_explicit_dynamic_exception_abi(self._tuple_iterator_value_type(typ))
            if self._is_dict_view_iterator_type(typ):
                return self._type_contains_explicit_dynamic_exception_abi(self._dict_view_iterator_value_type(typ))
        if isinstance(typ, HirUnresolvedType) and typ.name in getattr(self, "_classes", {}):
            fields = (
                getattr(self._classes[typ.name], "_field_types", {})
                or getattr(self._classes[typ.name], "_direct_field_types", {})
                or {}
            )
            return any(self._type_contains_explicit_dynamic_exception_abi(field_type) for field_type in fields.values())
        return False

    def _function_contains_try(self, func: HirFunction) -> bool:
        return any(isinstance(stmt, HirTry) for stmt in self._walk_statements(func.body))

    def _module_lifecycle_is_zero_cost_main_safe(self) -> bool:
        for decl in getattr(self, "_module_global_decls", []):
            if not self._module_global_is_zero_cost_main_safe(decl):
                return False
        return True

    def _module_global_is_zero_cost_main_safe(self, decl: HirVarDecl) -> bool:
        if getattr(decl, "name", None) == "__name__":
            return True
        typ = decl.resolved_type or decl.type_annotation
        class_name = self._class_name_from_type(typ)
        if class_name is not None:
            return self._module_global_class_initializer_is_zero_cost_safe(decl, class_name)
        if (
            isinstance(self._canonical_type(typ), HirFuncType)
            and self._module_global_callable_abi(decl) == "clean"
        ):
            initializer = getattr(decl, "initializer", None)
            return initializer is None or self._module_global_initializer_is_zero_cost_safe(initializer)
        if not self._module_global_cleanup_is_zero_cost_safe(typ):
            return False
        initializer = getattr(decl, "initializer", None)
        if initializer is None:
            return True
        return self._module_global_initializer_is_zero_cost_safe(initializer)

    def _module_global_cleanup_is_zero_cost_safe(self, typ: HirType | None) -> bool:
        typ = self._canonical_type(typ)
        if not self._type_needs_cleanup(typ):
            return True
        if self._variant_needs_cleanup(typ) or self._tuple_needs_cleanup(typ):
            return self._type_supports_zero_cost_fast_path(
                typ,
                allow_top_level_dynamic_data=True,
            )
        if isinstance(typ, HirArrayType):
            return self._runtime_container_element_supports_zero_cost_fast_path(typ.inner)
        if isinstance(typ, (HirListType, HirDictType, HirSetType)):
            return self._runtime_container_signature_supports_zero_cost_fast_path(typ)
        return False

    def _module_global_initializer_is_zero_cost_safe(self, initializer: HirExpression) -> bool:
        for node in self._walk_expressions(initializer):
            if self._expr_uses_dynamic_exception_abi_call(node):
                return False
            if not isinstance(node, HirCall):
                continue
            targets = self._call_target_functions(node)
            if not targets:
                if self._module_global_call_is_zero_cost_data_construction(node):
                    continue
                return False
            for resolved in targets:
                if self._call_target_uses_unbridgeable_explicit_exception_abi(node, resolved):
                    return False
        return True

    def _module_global_call_is_zero_cost_data_construction(self, call: HirCall) -> bool:
        callee = getattr(call, "callee", None)
        if not isinstance(callee, HirNameRef):
            return False
        target = getattr(callee, "resolved_def", None)
        if isinstance(target, HirVarDecl):
            target = getattr(target, "_class_alias", None)
        if not isinstance(target, HirClass):
            return False
        if getattr(call, "resolved_ctor", None) is not None:
            return False
        if getattr(call, "kw_unpack_args", None):
            return False
        if getattr(call, "kwargs", None):
            return False
        if not self._class_value_storage_supports_zero_cost_fast_path(target):
            return False
        return True

    def _call_target_functions(self, expr: HirCall) -> list[HirFunction]:
        targets: list[HirFunction] = []
        resolved = getattr(expr, "resolved_func", None)
        if isinstance(resolved, HirFunction):
            targets.append(resolved)
        for case in getattr(expr, "_variant_method_cases", []) or []:
            if len(case) >= 3 and isinstance(case[2], HirFunction):
                targets.append(case[2])
        for case in getattr(expr, "_type_object_static_method_cases", []) or []:
            if len(case) >= 2 and isinstance(case[1], HirFunction):
                targets.append(case[1])
        resolved = getattr(expr, "resolved_ctor", None)
        if isinstance(resolved, HirFunction):
            targets.append(resolved)
        for case in getattr(expr, "_interface_type_object_constructor_cases", []) or []:
            if isinstance(case, dict):
                ctor = case.get("ctor")
                if isinstance(ctor, HirFunction):
                    targets.append(ctor)
        for case in getattr(expr, "_variant_type_object_constructor_cases", []) or []:
            if isinstance(case, dict):
                ctor = case.get("ctor")
                if isinstance(ctor, HirFunction):
                    targets.append(ctor)
        if not targets and isinstance(getattr(expr, "callee", None), HirNameRef):
            resolved = getattr(expr.callee, "resolved_def", None)
            if isinstance(resolved, HirFunction):
                targets.append(resolved)
        seen: set[int] = set()
        unique: list[HirFunction] = []
        for target in targets:
            target_id = id(target)
            if target_id in seen:
                continue
            seen.add(target_id)
            unique.append(target)
        return unique

    def _module_global_class_initializer_is_zero_cost_safe(self, decl: HirVarDecl, class_name: str) -> bool:
        cls = self._classes.get(class_name)
        if cls is None or not self._module_global_class_supports_zero_cost_lifecycle(cls):
            return False
        initializer = getattr(decl, "initializer", None)
        if initializer is None:
            return True
        assign_func = getattr(decl, "_assign_func", None)
        if isinstance(assign_func, HirFunction):
            if self._static_function_uses_unbridgeable_explicit_exception_abi(assign_func):
                return False
            return self._module_global_initializer_is_zero_cost_safe(initializer)
        if not isinstance(initializer, HirCall) or not isinstance(initializer.callee, HirNameRef):
            return False
        target = initializer.callee.resolved_def
        if isinstance(target, HirVarDecl):
            target = getattr(target, "_class_alias", None)
        if not isinstance(target, HirClass) or target.name != class_name:
            return False
        ctor = self._resolved_constructor_for_call(initializer)
        if self._static_function_uses_unbridgeable_explicit_exception_abi(ctor):
            return False
        return self._module_global_initializer_is_zero_cost_safe(initializer)

    def _module_global_class_supports_zero_cost_lifecycle(self, cls: HirClass) -> bool:
        if self._is_generic_class_template(cls):
            return False
        if not self._exception_class_matches_builtin_base(cls.name):
            if not self._class_nominal_bases_support_zero_cost_storage(cls):
                return False
            if not self._class_fields_support_zero_cost_fast_path(cls):
                return False
        return True

    def _lower_nested_function(self, func: HirFunction):
        """Lower a nested function with captured variables."""
        saved_block = self._current_block
        saved_var_map = self._var_map.copy()
        saved_func = self._current_func
        saved_origin_module = self._current_function_origin_module
        saved_by_ref_capture_names = set(getattr(self, "_by_ref_capture_names", set()))
        saved_match_narrowing_stack = list(getattr(self, "_match_narrowing_stack", []))
        original_name = func.name

        lowered_name = self._nested_function_names.get(id(func))
        if lowered_name is None:
            owner_name = saved_func.name if saved_func is not None else "module"
            lowered_name = f"{owner_name}__local_{original_name}_{self._nested_function_counter}"
            self._nested_function_counter += 1
            self._nested_function_names[id(func)] = lowered_name

        try:
            func.name = lowered_name
            self._match_narrowing_stack = []
            mir_func = self._lower_function(func)
            self._nested_functions.append(mir_func)
        finally:
            func.name = original_name
            self._current_block = saved_block
            self._var_map = saved_var_map
            self._current_func = saved_func
            self._current_function_origin_module = saved_origin_module
            self._by_ref_capture_names = saved_by_ref_capture_names
            self._match_narrowing_stack = saved_match_narrowing_stack

    def _emit_function_exit_cleanups(self) -> None:
        self._emit_pending_destructors()
        if self._current_func is not None and self._current_func.name == "main":
            self._emit_module_lifecycle_call(MODULE_FINI_FUNCTION_NAME)

    def _needs_module_lifecycle_functions(self) -> bool:
        return bool(getattr(self, "_module_global_decls", []))

    def _emit_module_lifecycle_call(self, name: str) -> None:
        if not self._needs_module_lifecycle_functions():
            return
        if self._uses_zero_cost_exceptions() and self._active_zero_cost_unwind_label() is not None:
            self._emit_call_or_invoke(
                callee=MirOperand(kind="const", value=name),
                args=[],
                dest=None,
                return_type=None,
            )
            return
        self._current_block.instructions.append(MirInstr(
            opcode=Opcode.CALL,
            lhs=MirOperand(kind="const", value=name),
            rhs=MirOperand(kind="const", value=[]),
        ))

    def _lower_module_init_function(self) -> MirFunction:
        mf = self._begin_internal_module_function(MODULE_INIT_FUNCTION_NAME)
        self._emit_module_global_initializers()
        self._terminate_open_function_block()
        self._end_internal_module_function()
        return mf

    def _lower_module_fini_function(self) -> MirFunction:
        mf = self._begin_internal_module_function(MODULE_FINI_FUNCTION_NAME)
        self._emit_module_global_finalizers()
        self._terminate_open_function_block()
        self._end_internal_module_function()
        return mf

    def _begin_internal_module_function(self, name: str) -> MirFunction:
        exception_lowering_mode = self._internal_module_function_exception_lowering_mode(name)
        self._saved_internal_module_state = (
            self._current_func,
            self._current_block,
            self._var_map,
            self._cleanup_vars,
            self._by_ref_capture_names,
            self._exc_state,
            self._current_function_origin_module,
        )
        self._var_map = {}
        self._cleanup_vars = []
        self._by_ref_capture_names = set()
        self._current_function_origin_module = None
        mf = MirFunction(
            name=name,
            return_type=None,
            exception_lowering_mode=exception_lowering_mode,
        )
        mf.explicit_exception_abi_reason = None
        self._configure_exception_lowering(mf)
        self._current_func = mf
        entry = mf.new_block("entry")
        mf.entry_block = entry
        self._current_block = entry
        self._setup_function_exception_state(mf)
        return mf

    def _internal_module_function_exception_lowering_mode(self, name: str) -> ExceptionLoweringMode:
        if name not in {MODULE_INIT_FUNCTION_NAME, MODULE_FINI_FUNCTION_NAME}:
            raise ValueError(f"Unsupported internal module lifecycle function: {name}")
        if self._internal_module_function_supports_zero_cost_lifecycle(name):
            return ExceptionLoweringMode.ZERO_COST
        raise TypeError(
            f"{name}: unsupported zero-cost module lifecycle boundary "
            "(module_lifecycle_boundary); internal module lifecycle functions must use zero-cost exception lowering "
            "or be rejected at the boundary"
        )

    def _internal_module_function_supports_zero_cost_lifecycle(self, name: str) -> bool:
        return (
            name in {MODULE_INIT_FUNCTION_NAME, MODULE_FINI_FUNCTION_NAME}
            and getattr(self, "_module_lifecycle_zero_cost_enabled", False)
            and self._module_lifecycle_is_zero_cost_main_safe()
        )

    def _end_internal_module_function(self) -> None:
        (
            self._current_func,
            self._current_block,
            self._var_map,
            self._cleanup_vars,
            self._by_ref_capture_names,
            self._exc_state,
            self._current_function_origin_module,
        ) = self._saved_internal_module_state
        self._saved_internal_module_state = None

    def _terminate_open_function_block(self) -> None:
        if self._current_block is None or self._current_block.terminator is not None:
            return
        if (
            self._current_func is None
            or self._current_func.return_type is None
            or self._is_none_type(self._current_func.return_type)
        ):
            self._current_block.terminator = MirInstr(opcode=Opcode.RET_VOID)
            return
        default_value = self._zero_value(self._current_func, self._current_func.return_type)
        self._current_block.terminator = MirInstr(
            opcode=Opcode.RET,
            lhs=MirOperand(kind="var", value=default_value),
        )

    def _append_capture_params(self, func: HirFunction) -> None:
        by_ref_ids = {id(captured) for captured in getattr(func, "captured_by_ref", [])}
        for captured in getattr(func, "captured_vars", []):
            if any(param.name == captured.name for param in func.params):
                continue
            captured_type = captured.type_annotation or captured.resolved_type
            if id(captured) in by_ref_ids:
                captured_type = HirRefType(inner=captured_type)
            param = HirParam(name=captured.name, type_annotation=captured_type)
            if id(captured) in by_ref_ids:
                param._captured_by_ref = True
            else:
                param._captured_by_value = True
            func.params.append(param)

    def _preallocate_implicit_destructure_locals(self, func: HirFunction) -> None:
        for stmt in self._walk_statements(func.body):
            if not isinstance(stmt, HirAssign) or not isinstance(stmt.target, HirTupleLiteral):
                continue
            for target in stmt.target.elements:
                if not isinstance(target, HirNameRef) or target.name in self._var_map:
                    continue
                resolved = getattr(target, "resolved_def", None)
                if not isinstance(resolved, HirVarDecl) or not getattr(resolved, "_implicit_from_assignment", False):
                    continue
                typ = resolved.resolved_type or resolved.type_annotation
                if typ is None:
                    continue
                alloc_var = MirVar(name=f"%{target.name}_addr", type=typ)
                self._current_func.locals.append(alloc_var)
                self._current_block.instructions.append(MirInstr(opcode=Opcode.ALLOCA, dest=alloc_var))
                self._var_map[target.name] = alloc_var

    def _walk_statements(self, body):
        for stmt in body:
            yield stmt
            if isinstance(stmt, HirIf):
                yield from self._walk_statements(stmt.then_body)
                for _, elif_body in stmt.elif_clauses:
                    yield from self._walk_statements(elif_body)
                if stmt.else_body:
                    yield from self._walk_statements(stmt.else_body)
            elif isinstance(stmt, HirMatch):
                for case in stmt.cases:
                    yield from self._walk_statements(case.body)
            elif isinstance(stmt, HirWhile):
                yield from self._walk_statements(stmt.body)
            elif isinstance(stmt, HirFor):
                yield from self._walk_statements(stmt.body)
            elif isinstance(stmt, HirTry):
                yield from self._walk_statements(stmt.body)
                for _, _, except_body in stmt.except_clauses:
                    yield from self._walk_statements(except_body)
                yield from self._walk_statements(stmt.finally_body)

    def _walk_reachable_statements(self, body):
        for stmt in body:
            yield from self._walk_statements([stmt])
            if not self._function_support_stmt_can_fallthrough(stmt):
                break

    def _walk_top_level_statements(self, body):
        yield from body

    def _lowered_function_name(self, func: HirFunction) -> str:
        if getattr(func, "_local_function", False):
            return self._nested_function_names.get(id(func), func.name)
        owner = getattr(func, "_owner_class_name", None)
        if owner is not None and not func.name.startswith(f"{owner}__"):
            return self._external_dependency_abi_function_name(func, f"{owner}__{func.name}")
        return self._external_dependency_abi_function_name(func, func.name)

    def _external_dependency_abi_function_name(self, func: HirFunction | None, base_name: str) -> str:
        if func is None:
            return base_name
        origin_module = getattr(func, "_origin_module_name", None)
        if (
            not getattr(self, "_externalize_imported_dependencies", False)
            or origin_module is None
            or origin_module == getattr(self, "_module_name", None)
            or base_name.startswith(f"{origin_module}__")
        ):
            return base_name
        return f"{origin_module}__{base_name}"
