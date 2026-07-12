"""Function lowering 的 zero_cost_support 职责分片 4。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.hir.type_identity import semantic_types_equal

from cyc.mir.functions import (
    HirArrayType,
    HirClass,
    HirDel,
    HirFuncType,
    HirFunction,
    HirListType,
    HirModule,
    HirRefType,
    HirType,
    HirUnresolvedType,
    decorators_mark_const_method,
    decorators_mark_interface,
    decorators_mark_overload,
    decorators_mark_staticmethod,
    project_callable_storage_fields_for_abi,
)

class _FunctionLoweringZeroCostSupport04:
    """封装 zero_cost_support 相关的 MIR lowering 行为。"""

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
            if not semantic_types_equal(
                self._canonical_type(fields[field_name]),
                canonical_field_type,
            ):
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
