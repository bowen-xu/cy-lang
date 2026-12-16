"""Class field callable storage metadata analysis."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

__all__: list[str] = ["FunctionFieldCallableMetadataMixin"]

from cyc.hir.decorators import (
    decorators_mark_const_method,
    decorators_mark_interface,
    decorators_mark_overload,
    decorators_mark_staticmethod,
)
from cyc.hir.nodes import (
    HirArrayType,
    HirClass,
    HirDel,
    HirFunction,
    HirFuncType,
    HirModule,
    HirRefType,
    HirType,
    HirUnresolvedType,
)
from cyc.hir.type_identity import semantic_types_equal
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.function_contract import ClassCallableFieldStorageMetadata
from cyc.mir.function_host import FunctionLoweringHost


class FunctionFieldCallableMetadataMixin:
    """Encapsulate MIR lowering behavior for zero_cost_support."""

    def _del_stmt_supports_zero_cost_fast_path(
        self: FunctionLoweringHost, stmt: HirDel
    ) -> bool:
        target_type = self._canonical_type(stmt.target.resolved_type)
        if not isinstance(target_type, HirRefType):
            return False
        inner = self._canonical_type(target_type.inner)
        if isinstance(inner, HirArrayType):
            return self._type_supports_zero_cost_fast_path(
                inner.inner,
                allow_top_level_dynamic_data=False,
            )
        if isinstance(inner, HirUnresolvedType) and inner.name in self._classes:
            return self._class_ref_supports_zero_cost_fast_path(
                self._classes[inner.name]
            )
        return False

    def _function_decorators_support_zero_cost_fast_path(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        calls = func.decorator_calls or []
        names = set(func.decorators or [])
        if not calls and not names:
            return True
        if func.symbol_identity.owner_name or (
            func.params and func.params[0].name == "self"
        ):
            return self._method_decorators_support_zero_cost_fast_path(func)
        if calls:
            return all(
                decorators_mark_overload([decorator])
                or decorators_mark_interface([decorator])
                or decorators_mark_staticmethod([decorator])
                for decorator in calls
            )
        return names <= {"staticmethod", "overload", "interface"}

    def _method_decorators_support_zero_cost_fast_path(
        self: FunctionLoweringHost, func: HirFunction
    ) -> bool:
        calls = func.decorator_calls or []
        names = set(func.decorators or [])
        if calls:
            return all(
                decorators_mark_const_method([decorator])
                or decorators_mark_staticmethod([decorator])
                or decorators_mark_overload([decorator])
                or decorators_mark_interface([decorator])
                for decorator in calls
            )
        return names <= {"const", "staticmethod", "overload", "interface"}

    def _class_methods_support_zero_cost_fast_path(
        self: FunctionLoweringHost, class_name: str
    ) -> bool:
        cls = self._classes.get(class_name)
        if cls is None:
            return False
        if self._exception_class_matches_builtin_base(class_name):
            return True
        return self._class_fields_support_zero_cost_fast_path(cls)

    def _method_owner_supports_zero_cost_fast_path(
        self: FunctionLoweringHost, func: HirFunction, class_name: str
    ) -> bool:
        if self._class_methods_support_zero_cost_fast_path(class_name):
            return True
        cls = self._classes.get(class_name)
        if cls is None:
            return False
        if self._exception_class_matches_builtin_base(class_name):
            return True
        return func.name != "__del__"

    def _mark_clean_callable_field_storage(
        self: FunctionLoweringHost, hir_module: HirModule
    ) -> None:
        module_state = self.capture_function_module_state()
        self.apply_function_module_state(
            replace(module_state, class_callable_storage={})
        )
        for decl in hir_module.declarations:
            if not isinstance(decl, HirClass):
                continue
            clean_fields: set[str] = set()
            clean_storage_fields: dict[str, CallableStorageAbi] = {}
            if not self._is_generic_class_template(
                decl
            ) and self._class_value_storage_supports_zero_cost_fast_path(decl):
                fields = decl.field_types or decl.direct_field_types
                clean_storage_fields = {
                    name: storage_abi
                    for name, field_type in fields.items()
                    if (
                        storage_abi := self._callable_storage_abi_for_clean_signature(
                            field_type
                        )
                    )
                    is not None
                }
                clean_fields = {
                    name
                    for name, storage_abi in clean_storage_fields.items()
                    if storage_abi.kind == "callable"
                }
            self.function_class_callable_storage[decl.name] = (
                ClassCallableFieldStorageMetadata(
                    clean_field_names=frozenset(clean_fields),
                    field_storage_abis=clean_storage_fields,
                )
            )

    def _class_field_clean_callable_storage_abi(
        self: FunctionLoweringHost,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> CallableStorageAbi | None:
        if self._callable_storage_abi_for_clean_signature(field_type) is None:
            return None
        if class_name is None:
            return self._clean_callable_field_metadata_without_class_hint(
                field_name,
                field_type,
                lambda metadata: metadata.field_storage_abis,
            )
        cls = self._classes.get(class_name)
        if cls is None:
            return None
        metadata = self.function_class_callable_storage.get(cls.name)
        return None if metadata is None else metadata.field_storage_abis.get(field_name)

    def _class_field_clean_callable_storage_abi_kind(
        self: FunctionLoweringHost,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
        expected_kind: str,
    ) -> bool:
        abi = self._class_field_clean_callable_storage_abi(
            class_name, field_name, field_type
        )
        return abi is not None and abi.kind == expected_kind

    def _class_field_uses_clean_callable_storage(
        self: FunctionLoweringHost,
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
            )
        cls = self._classes.get(class_name)
        if cls is None:
            return False
        metadata = self.function_class_callable_storage.get(cls.name)
        return metadata is not None and field_name in metadata.clean_field_names

    def _clean_callable_field_name_without_class_hint(
        self: FunctionLoweringHost,
        field_name: str,
        field_type: HirType | None,
    ) -> bool:
        if field_type is None:
            return False
        canonical_field_type = self._canonical_type(field_type)
        matches: list[bool] = []
        for cls in self._classes.values():
            fields = cls.field_types or cls.direct_field_types
            if field_name not in fields:
                continue
            if not semantic_types_equal(
                self._canonical_type(fields[field_name]),
                canonical_field_type,
            ):
                continue
            metadata = self.function_class_callable_storage.get(cls.name)
            if metadata is not None and field_name in metadata.clean_field_names:
                matches.append(True)
        return len(matches) == 1

    def _clean_callable_field_metadata_without_class_hint[ValueT](
        self: FunctionLoweringHost,
        field_name: str,
        field_type: HirType | None,
        select: Callable[
            [ClassCallableFieldStorageMetadata],
            Mapping[str, ValueT],
        ],
    ) -> ValueT | None:
        if field_type is None:
            return None
        canonical_field_type = self._canonical_type(field_type)
        matches: list[ValueT] = []
        for cls in self._classes.values():
            fields = cls.field_types or cls.direct_field_types
            if field_name not in fields:
                continue
            if not semantic_types_equal(
                self._canonical_type(fields[field_name]),
                canonical_field_type,
            ):
                continue
            class_metadata = self.function_class_callable_storage.get(cls.name)
            if class_metadata is None:
                continue
            values = select(class_metadata)
            if field_name in values:
                matches.append(values[field_name])
        return matches[0] if len(matches) == 1 else None
