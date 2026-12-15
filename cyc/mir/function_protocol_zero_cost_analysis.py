"""Zero-cost analysis for protocols and iterators."""

from __future__ import annotations

from collections.abc import Sequence

__all__: list[str] = ["FunctionProtocolZeroCostAnalysisMixin"]

from cyc.hir.nodes import (
    HirCall,
    HirClass,
    HirDictType,
    HirFor,
    HirFunction,
    HirFuncType,
    HirListType,
    HirNameRef,
    HirRaise,
    HirSetType,
    HirStatement,
    HirTry,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVarDecl,
)
from cyc.mir.function_host import FunctionLoweringHost


class FunctionProtocolZeroCostAnalysisMixin:
    """Encapsulate MIR lowering behavior for zero_cost_support."""

    def _class_field_clean_callable_dict_value_abi(
        self: FunctionLoweringHost,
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
                lambda metadata: metadata.dict_field_abis,
            )
        cls = (self)._classes.get(class_name)
        if cls is None:
            return None
        metadata = self.function_class_callable_storage.get(cls.name)
        return None if metadata is None else metadata.dict_field_abis.get(field_name)

    def _class_field_clean_callable_dict_tuple_abis(
        self: FunctionLoweringHost,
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
                lambda metadata: metadata.dict_tuple_field_abis,
            )
        cls = (self)._classes.get(class_name)
        if cls is None:
            return None
        metadata = self.function_class_callable_storage.get(cls.name)
        return (
            None if metadata is None else metadata.dict_tuple_field_abis.get(field_name)
        )

    def _class_field_clean_callable_dict_list_elem_abi(
        self: FunctionLoweringHost,
        class_name: str | None,
        field_name: str,
        field_type: HirType | None,
    ) -> str | None:
        if (
            self._dict_value_list_elem_callable_abi_for_clean_signature(field_type)
            != "clean"
        ):
            return None
        if class_name is None:
            return self._clean_callable_field_metadata_without_class_hint(
                field_name,
                field_type,
                lambda metadata: metadata.dict_list_field_abis,
            )
        cls = (self)._classes.get(class_name)
        if cls is None:
            return None
        metadata = self.function_class_callable_storage.get(cls.name)
        return (
            None if metadata is None else metadata.dict_list_field_abis.get(field_name)
        )

    def _zero_cost_try_nested_raise_ids(
        self: FunctionLoweringHost,
        body: Sequence[HirStatement],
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

    def _stmt_uses_iterator_protocol_lowering(
        self: FunctionLoweringHost,
        stmt: HirStatement,
    ) -> bool:
        return (
            isinstance(stmt, HirFor)
            and stmt.loop_dispatch.iterator_iter_function is not None
            and stmt.loop_dispatch.iterator_next_function is not None
        )

    def _stmt_uses_sequence_protocol_lowering(
        self: FunctionLoweringHost,
        stmt: HirStatement,
    ) -> bool:
        return (
            isinstance(stmt, HirFor)
            and stmt.loop_dispatch.sequence_len_function is not None
            and stmt.loop_dispatch.sequence_getitem_function is not None
        )

    def _sequence_protocol_stmt_supports_zero_cost_fast_path(
        self: FunctionLoweringHost,
        stmt: HirFor,
    ) -> bool:
        len_candidate = stmt.loop_dispatch.sequence_len_function
        getitem_candidate = stmt.loop_dispatch.sequence_getitem_function
        len_method = len_candidate if isinstance(len_candidate, HirFunction) else None
        getitem_method = (
            getitem_candidate if isinstance(getitem_candidate, HirFunction) else None
        )
        return self._sequence_protocol_methods_support_zero_cost_fast_path(
            len_method,
            getitem_method,
        )

    def _sequence_protocol_methods_support_zero_cost_fast_path(
        self: FunctionLoweringHost,
        len_method: HirFunction | None,
        getitem_method: HirFunction | None,
    ) -> bool:
        return self._sequence_protocol_method_supports_zero_cost_fast_path(
            len_method
        ) and self._sequence_protocol_method_supports_zero_cost_fast_path(
            getitem_method
        )

    def _sequence_protocol_method_supports_zero_cost_fast_path(
        self: FunctionLoweringHost,
        method: HirFunction | None,
    ) -> bool:
        if not isinstance(method, HirFunction):
            return False
        return self._function_supports_zero_cost_fast_path(method)

    def _iterator_protocol_stmt_supports_zero_cost_fast_path(
        self: FunctionLoweringHost,
        stmt: HirFor,
    ) -> bool:
        iter_method = stmt.loop_dispatch.iterator_iter_function
        next_opt_method = stmt.loop_dispatch.iterator_next_opt_function
        next_method = stmt.loop_dispatch.iterator_next_function
        effective_next = (
            next_opt_method
            if isinstance(next_opt_method, HirFunction)
            else next_method
        )
        if not isinstance(iter_method, HirFunction) or not isinstance(
            effective_next, HirFunction
        ):
            return False
        if not self._iterator_iter_method_supports_zero_cost_fast_path(iter_method):
            return False
        return self._iterator_next_method_supports_zero_cost_fast_path(effective_next)

    def _iterator_iter_method_supports_zero_cost_fast_path(
        self: FunctionLoweringHost,
        method: HirFunction | None,
    ) -> bool:
        if not isinstance(method, HirFunction):
            return False
        return self._function_supports_zero_cost_fast_path(method)

    def _iterator_next_method_supports_zero_cost_fast_path(
        self: FunctionLoweringHost,
        method: HirFunction | None,
    ) -> bool:
        if not isinstance(method, HirFunction):
            return False
        return self._function_supports_zero_cost_fast_path(method)

    def _local_var_decl_supports_zero_cost_fast_path(
        self: FunctionLoweringHost,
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
        typ = (stmt).resolved_type or stmt.type_annotation
        typ = self._canonical_type(typ)
        if isinstance(typ, HirFuncType):
            if stmt.initializer is None:
                return True
            if self._callable_decl_has_later_legacy_redefinition(
                stmt, current_func
            ) and (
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
                    if isinstance(stmt.function_alias_target, HirFunction)
                    else None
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
            if typ is None:
                return False
            if self._expr_matches_clean_callable_storage(
                stmt.initializer,
                typ,
                storage_abi,
                self._clean_callable_param_names(current_func),
            ):
                return True
        if isinstance(
            typ, HirTupleType
        ) and self._tuple_decl_uses_clean_callable_storage(
            stmt,
            self._clean_callable_param_names(current_func),
            clean_callable_tuple_names,
        ):
            return True
        if (
            self._type_is_top_level_vref_tuple(typ)
            and stmt.initializer is not None
            and not self._expr_creates_cleanup_temporary(stmt.initializer)
        ):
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
        if self._list_iterator_decl_uses_clean_vref_storage(
            stmt, clean_vref_list_iterator_names
        ):
            return True
        if self._dict_view_iterator_decl_uses_clean_vref_storage(
            stmt, clean_vref_dict_view_iterator_names
        ):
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
            return self._function_signature_supports_no_unwind_container_fast_path(
                current_func
            )
        if self._dict_decl_uses_clean_callable_storage(
            stmt,
            self._clean_callable_param_names(current_func),
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
            clean_tuple_names=clean_callable_tuple_names,
        ):
            return self._function_signature_supports_no_unwind_container_fast_path(
                current_func
            )
        if self._set_decl_uses_clean_callable_storage(
            stmt,
            self._clean_callable_param_names(current_func),
            clean_callable_set_names,
        ):
            return self._function_signature_supports_no_unwind_container_fast_path(
                current_func
            )
        if self._type_contains_explicit_dynamic_exception_abi(typ):
            return False
        return self._function_allows_owned_runtime_container_fast_path(current_func)

    def _local_exact_class_value_decl_supports_zero_cost_fast_path(
        self: FunctionLoweringHost,
        stmt: HirVarDecl,
        typ: HirType | None,
    ) -> bool:
        typ = self._canonical_type(typ)
        if not isinstance(typ, HirUnresolvedType):
            return False
        cls = (self)._classes.get(typ.name)
        if cls is None:
            return False
        if not self._class_fields_support_zero_cost_fast_path(cls):
            return False
        initializer = (stmt).initializer
        if initializer is None:
            return True
        if not isinstance(initializer, HirCall) or not isinstance(
            initializer.callee, HirNameRef
        ):
            return False
        target = initializer.callee.resolved_def
        if isinstance(target, HirVarDecl):
            target = target.class_alias_target
        return isinstance(target, HirClass) and target.name == cls.name
