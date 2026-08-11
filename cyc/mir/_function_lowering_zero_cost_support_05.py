"""Function lowering 的 zero_cost_support 职责分片 5。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.functions import (
    HirCall,
    HirClass,
    HirDictType,
    HirFor,
    HirFuncType,
    HirFunction,
    HirListType,
    HirNameRef,
    HirRaise,
    HirSetType,
    HirTry,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)

class _FunctionLoweringZeroCostSupport05:
    """封装 zero_cost_support 相关的 MIR lowering 行为。"""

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
                    or self._callable_target_can_use_clean_abi(
                        stmt.function_alias_target
                    )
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
            target = target.class_alias_target
        return isinstance(target, HirClass) and target.name == cls.name
