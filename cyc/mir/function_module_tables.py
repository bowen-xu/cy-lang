"""Module function signature and runtime table preparation."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace

__all__: list[str] = ["FunctionModuleTableMixin"]

from cyc.hir.nodes import (
    HirClass,
    HirCrefType,
    HirFunction,
    HirFuncType,
    HirModule,
    HirProtocol,
    HirRefType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.protocol_defaults import protocol_default_function
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.function_contract import FunctionCaptureParameterModes
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import (
    MirFunction,
    MirModule,
    MirTypeObjectConstructorEntry,
    MirTypeObjectConstructorTable,
    MirTypeObjectStaticWitnessEntry,
    MirTypeObjectStaticWitnessTable,
)
from cyc.mir.variant_contract import TypeObjectConstructorCase, TypeObjectStaticCase
from cyc.vref_abi import (
    type_object_constructor_argument_key,
    type_object_constructor_helper_symbol,
    type_object_constructor_table_symbol,
    type_object_static_witness_table_symbol,
)


@dataclass(frozen=True, slots=True)
class _RefReturnCallableProjection:
    """Strongly typed projection of a ref return value across existing fixed-depth fields."""

    direct: str | None = None
    tuple_elements: tuple[str | None, ...] | None = None
    tuple_list_elements: tuple[str | None, ...] | None = None
    tuple_tuple_elements: tuple[tuple[str | None, ...] | None, ...] | None = None
    tuple_dict_values: tuple[str | None, ...] | None = None


def _direct_callable_abi(abi: CallableStorageAbi | None) -> str | None:
    return "clean" if abi is not None and abi.kind == "callable" else None


def _tuple_callable_abis(
    abi: CallableStorageAbi | None,
) -> tuple[str | None, ...] | None:
    if abi is None or abi.kind != "tuple":
        return None
    projected = tuple(
        _direct_callable_abi(child) for child in abi.children_for("tuple")
    )
    return projected if any(value is not None for value in projected) else None


def _project_ref_return_callable_storage(
    ref_abi: CallableStorageAbi,
) -> _RefReturnCallableProjection:
    inner = ref_abi.child("ref")
    if inner is None:
        return _RefReturnCallableProjection()
    tuple_children = inner.children_for("tuple")
    tuple_list_elements = tuple(
        _direct_callable_abi(child.child("list")) if child is not None else None
        for child in tuple_children
    )
    tuple_tuple_elements = tuple(
        _tuple_callable_abis(child) for child in tuple_children
    )
    tuple_dict_values = tuple(
        _direct_callable_abi(child.child("dict_value")) if child is not None else None
        for child in tuple_children
    )
    return _RefReturnCallableProjection(
        direct=_direct_callable_abi(inner),
        tuple_elements=_tuple_callable_abis(inner),
        tuple_list_elements=(
            tuple_list_elements
            if any(value is not None for value in tuple_list_elements)
            else None
        ),
        tuple_tuple_elements=(
            tuple_tuple_elements
            if any(value is not None for value in tuple_tuple_elements)
            else None
        ),
        tuple_dict_values=(
            tuple_dict_values
            if any(value is not None for value in tuple_dict_values)
            else None
        ),
    )


class FunctionModuleTableMixin:
    """Encapsulates MIR lowering behavior related to module_surface."""

    def _function_signature(
        self: FunctionLoweringHost, func: HirFunction, *, cls: HirClass | None = None
    ) -> MirFunction:
        saved_state = self.capture_function_execution_state()

        return_type = self._function_effective_return_type(func)
        mf = MirFunction(
            name=self._lowered_function_name(func),
            source_name=func.symbol_identity.source_name,
            owner_type_name=cls.name if cls is not None else None,
            is_constructor=(
                cls is not None and func.symbol_identity.source_name == "__init__"
            ),
            return_type=return_type,
        )
        self._configure_function_return_callable_abi(mf, func, return_type)
        if cls is not None:
            mf.is_method = True
            mf.binds_receiver = self._method_binds_receiver(func)
            self._configure_function_exception_abi_metadata(mf, func, is_method=True)
        else:
            self._configure_function_exception_abi_metadata(mf, func, is_method=False)
        self.apply_function_execution_state(
            replace(
                saved_state,
                current_function=mf,
                variables={},
                by_ref_capture_names=set(),
                capture_parameter_modes=FunctionCaptureParameterModes(),
            )
        )
        if cls is not None:
            if mf.binds_receiver:
                self._append_method_self_param(func, cls.name)
                user_params = func.params[1:]
            else:
                user_params = func.params
            _ = self._append_user_param_vars(user_params)
        else:
            self._append_capture_params(func)
            _ = self._append_user_param_vars(func.params)
        self.apply_function_execution_state(saved_state)
        return mf

    def _configure_function_return_callable_abi(
        self: FunctionLoweringHost,
        mf: MirFunction,
        func: HirFunction,
        return_type: HirType | None,
    ) -> None:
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
            mf.return_callable_storage_abi = (
                self._callable_storage_abi_for_clean_signature(return_type)
            )
        if self._function_returns_clean_callable_tuple_value(func):
            mf.return_tuple_elem_callable_abis = (
                self._tuple_type_callable_abis_for_clean_signature(return_type)
            )
        tuple_ref_inner_abis = (
            self._tuple_type_ref_inner_callable_abis_for_clean_signature(return_type)
        )
        if tuple_ref_inner_abis is not None:
            mf.return_tuple_elem_ref_inner_callable_abis = tuple_ref_inner_abis
        return_type = self._canonical_type(return_type)
        if isinstance(
            return_type, (HirRefType, HirCrefType)
        ) and self._function_returns_clean_ref_callable_storage_value(func):
            inner_type = self._canonical_type(return_type.inner)
            inner_storage_abi = self._callable_storage_abi_for_clean_signature(
                inner_type
            )
            if inner_storage_abi is not None:
                mf.return_ref_inner_callable_storage_abi = inner_storage_abi
                ref_storage_abi = self._callable_storage_abi_for_clean_signature(
                    return_type
                )
                if ref_storage_abi is None:
                    return
                projected = _project_ref_return_callable_storage(ref_storage_abi)
                if isinstance(inner_type, HirFuncType):
                    mf.return_ref_inner_callable_abi = projected.direct
                elif isinstance(inner_type, HirTupleType):
                    mf.return_ref_inner_tuple_elem_callable_abis = (
                        projected.tuple_elements
                    )
                    mf.return_ref_inner_tuple_elem_list_elem_callable_abis = (
                        projected.tuple_list_elements
                    )
                    mf.return_ref_inner_tuple_elem_tuple_elem_callable_abis = (
                        projected.tuple_tuple_elements
                    )
                    mf.return_ref_inner_tuple_elem_dict_value_callable_abis = (
                        projected.tuple_dict_values
                    )

    def _iter_namespace_class_declarations(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> Iterator[HirClass]:
        seen: set[int] = set()
        top_level_names = {
            decl.name for decl in hir_module.declarations if isinstance(decl, HirClass)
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

    def _lower_class_once(
        self: FunctionLoweringHost, cls: HirClass, mir: MirModule
    ) -> None:
        class_id = id(cls)
        class_key = (cls.provenance.origin_module_name, cls.name)
        if class_id in self._lowered_class_ids or class_key in self._lowered_class_keys:
            return
        self._lowered_class_ids.add(class_id)
        self._lowered_class_keys.add(class_key)
        self._lower_class(cls, mir)

    def _register_type_object_static_witness_table(
        self: FunctionLoweringHost,
        *,
        target_name: str,
        method_name: str,
        cases: Sequence[TypeObjectStaticCase],
    ) -> str:
        module_state = self.capture_function_module_state()
        ordinal = module_state.static_witness_table_counter
        self.apply_function_module_state(
            replace(module_state, static_witness_table_counter=ordinal + 1)
        )
        symbol = type_object_static_witness_table_symbol(
            target_name=target_name,
            method_name=method_name,
            ordinal=ordinal,
        )
        entries: list[MirTypeObjectStaticWitnessEntry] = []
        for actual_type, method in cases:
            entries.append(
                MirTypeObjectStaticWitnessEntry(
                    actual_type_id=self._runtime_type_id(actual_type),
                    function_name=self._lowered_function_name(method),
                )
            )
        self._type_object_static_witness_tables.append(
            MirTypeObjectStaticWitnessTable(
                symbol=symbol,
                target_name=target_name,
                method_name=method_name,
                entries=entries,
            )
        )
        return symbol

    def _register_type_object_constructor_table(
        self: FunctionLoweringHost,
        *,
        target_name: str,
        cases: Sequence[TypeObjectConstructorCase],
    ) -> str:
        module_state = self.capture_function_module_state()
        ordinal = module_state.constructor_table_counter
        self.apply_function_module_state(
            replace(module_state, constructor_table_counter=ordinal + 1)
        )
        symbol = type_object_constructor_table_symbol(
            target_name=target_name, ordinal=ordinal
        )
        entries: list[MirTypeObjectConstructorEntry] = []
        for case in cases:
            class_name = case.class_definition.name
            ctor = case.constructor
            ctor_name = None
            if isinstance(ctor, HirFunction):
                ctor_name = self._constructor_name(class_name, ctor)
            entries.append(
                MirTypeObjectConstructorEntry(
                    actual_type_id=self._runtime_type_id(case.actual_type),
                    result_index=case.result_index,
                    constructor_name=ctor_name,
                    class_name=class_name,
                )
            )
        self._type_object_constructor_tables.append(
            MirTypeObjectConstructorTable(
                symbol=symbol,
                target_name=target_name,
                entries=entries,
            )
        )
        return symbol

    def _enable_type_object_constructor_table_helpers(
        self: FunctionLoweringHost,
        *,
        table_symbol: str,
        cases: Sequence[TypeObjectConstructorCase],
        arg_types: tuple[HirType | None, ...],
        arg_callable_abis: tuple[str | None, ...] = (),
        arg_callable_storage_abis: tuple[CallableStorageAbi | None, ...] | None = None,
    ) -> None:
        for table in self._type_object_constructor_tables:
            if table.symbol != table_symbol:
                continue
            if len(table.entries) != len(cases):
                raise ValueError(
                    f"type-object constructor table {table_symbol} case count changed"
                )
            for entry, case in zip(table.entries, cases):
                class_name = case.class_definition.name
                entry.class_name = class_name
                entry.arg_types = tuple(arg_types)
                abi_tuple = tuple(arg_callable_abis) or tuple(
                    None for _ in entry.arg_types
                )
                entry.arg_callable_abis = abi_tuple
                entry.arg_callable_storage_abis = tuple(
                    arg_callable_storage_abis or ()
                ) or tuple(None for _ in entry.arg_types)
                entry.helper_name = type_object_constructor_helper_symbol(
                    module_name=(
                        case.class_definition.provenance.origin_module_name
                        or (self)._module_name
                        or "module"
                    ),
                    actual_name=class_name,
                    arg_key=type_object_constructor_argument_key(
                        self._type_object_constructor_arg_key_items(entry)
                    ),
                )
            return
        raise ValueError(f"missing type-object constructor table {table_symbol}")

    def _type_object_constructor_arg_key_items(
        self: FunctionLoweringHost, entry: MirTypeObjectConstructorEntry
    ) -> tuple[tuple[HirType | None, str | None], ...]:
        storage_abis = tuple((entry).arg_callable_storage_abis or ())
        abi_flags = tuple((entry).arg_callable_abis or ())
        items: list[tuple[HirType | None, str | None]] = []
        for index, arg_type in enumerate(tuple((entry).arg_types or ())):
            storage_abi = storage_abis[index] if index < len(storage_abis) else None
            abi_flag = abi_flags[index] if index < len(abi_flags) else None
            items.append(
                (
                    arg_type,
                    storage_abi.describe() if storage_abi is not None else abi_flag,
                )
            )
        return tuple(items)

    def _lower_protocol_defaults(
        self: FunctionLoweringHost, protocol: HirProtocol, mir: MirModule
    ) -> None:
        for method in protocol.all_methods or protocol.methods:
            default_func = protocol_default_function(protocol, method)
            if default_func is not None:
                if default_func.name in self._lowered_protocol_default_names:
                    continue
                self._lowered_protocol_default_names.add(default_func.name)
                mir.functions.append(self._lower_function(default_func))

    def _collect_runtime_vref_method_names(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> set[str]:
        names: set[str] = set()
        for target in self._collect_runtime_vref_target_names(hir_module):
            target_cls = self._vref_class_for_target_name(target)
            if target_cls is not None:
                for cls in self._vref_runtime_classes_for_target(target_cls.name):
                    for method in self._vref_class_interface_methods_for_target_name(
                        target
                    ):
                        resolved = self._vref_runtime_class_actual_method(cls, method)
                        if (
                            resolved is not None
                            and self._vref_method_requires_legacy_actual_abi(resolved)
                        ):
                            names.add(self._lowered_function_name(resolved))
        for protocol in (self)._protocols.values():
            self._collect_runtime_vref_methods_for_protocol(protocol, names)
        return names

    def _collect_runtime_vref_reachable_method_names(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> set[str]:
        names: set[str] = set()
        for target in self._collect_runtime_vref_target_names(hir_module):
            target_cls = self._vref_class_for_target_name(target)
            if target_cls is not None:
                for cls in self._vref_runtime_classes_for_target(target_cls.name):
                    for method in self._vref_class_interface_methods_for_target_name(
                        target
                    ):
                        resolved = self._vref_runtime_class_actual_method(cls, method)
                        if resolved is not None:
                            names.add(self._lowered_function_name(resolved))
        for protocol in (self)._protocols.values():
            self._collect_runtime_vref_reachable_methods_for_protocol(protocol, names)
        return names

    def _prepare_vref_callable_param_abi_metadata(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> None:
        self._clear_vref_callable_param_abi_metadata(hir_module)
        for target in self._collect_runtime_vref_target_names(hir_module):
            target_cls = self._vref_class_for_target_name(target)
            if target_cls is not None:
                for method in self._vref_class_interface_methods_for_target_name(
                    target
                ):
                    actuals: list[HirFunction] = []
                    for cls in self._vref_runtime_classes_for_target(target_cls.name):
                        resolved = self._vref_runtime_class_actual_method(cls, method)
                        if resolved is None:
                            continue
                        if cls.name == target and (resolved).is_interface_abi:
                            continue
                        actuals.append(resolved)
                    self._update_vref_callable_param_abi_metadata(method, actuals)
        for protocol in (self)._protocols.values():
            protocol_type = HirUnresolvedType(name=protocol.name)
            runtime_class_names = set(protocol.runtime_class_names)
            for keyed_names in (protocol.runtime_class_names_by_key).values():
                runtime_class_names.update(keyed_names)
            for method in protocol.all_methods or protocol.methods:
                protocol_actuals: list[HirFunction] = []
                for class_name in runtime_class_names:
                    cls = (self)._classes.get(class_name)
                    if cls is None:
                        continue
                    resolved = self._runtime_vref_requirement_method(
                        cls, protocol, method, protocol_type
                    )
                    if resolved is not None:
                        protocol_actuals.append(resolved)
                self._update_vref_callable_param_abi_metadata(method, protocol_actuals)

    def _clear_vref_callable_param_abi_metadata(
        self: FunctionLoweringHost,
        _hir_module: HirModule,
    ) -> None:
        module_state = self.capture_function_module_state()
        self.apply_function_module_state(
            replace(module_state, vref_clean_callable_param_indices={})
        )
