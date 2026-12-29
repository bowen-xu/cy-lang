"""Analyze callable storage path state before entering a try."""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

from cyc.hir.nodes import (
    HirAssign,
    HirFor,
    HirFunction,
    HirFuncType,
    HirNameRef,
    HirStatement,
    HirTry,
    HirVarDecl,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext, TryCallableContext
from cyc.mir.exception_flow_host import ExceptionFlowHost
from cyc.mir.exception_try_callable_path import (
    FunctionTryCallableContextIndex,
    find_try_callable_context_in_body,
    index_try_callable_contexts_in_body,
)
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirFunction
from cyc.mir.lowering_session_facade import MirLoweringSessionFacade

__all__: list[str] = ["ExceptionTryCallableContextMixin"]


@dataclass(frozen=True, slots=True)
class _HostCallableEnvStamp:
    """Capture module, class, and callable tables read by pre-try callable analysis."""

    signature: tuple[object, ...]

    @classmethod
    def from_host(cls, host: FunctionLoweringHost) -> _HostCallableEnvStamp:
        """Read the current callable-analysis environment stamp from ``host``."""

        classes = host._classes
        class_fields = host._class_fields
        class_methods = host._class_methods
        protocols = host._protocols
        lowered_class_ids = host._lowered_class_ids
        external_types = host._external_dependency_value_type_names
        external_origins = host._external_dependency_value_type_origins
        external_funcs = host._external_function_declaration_names
        nested_names = host._nested_function_names
        protocol_defaults = host._lowered_protocol_default_names
        module_globals = host._module_global_decls
        legacy_targets = host._legacy_callable_storage_target_names
        vref_methods = host.function_runtime_vref_method_names
        vref_reachable = host.function_runtime_vref_reachable_method_names
        vref_clean_params = host._vref_clean_callable_param_indices
        class_callable_storage = host.function_class_callable_storage
        return cls(
            signature=(
                host._module_name,
                host._current_function_origin_module,
                host._module_lifecycle_zero_cost_enabled,
                id(classes),
                len(classes),
                id(class_fields),
                len(class_fields),
                id(class_methods),
                len(class_methods),
                id(protocols),
                len(protocols),
                id(lowered_class_ids),
                len(lowered_class_ids),
                id(external_types),
                len(external_types),
                id(external_origins),
                len(external_origins),
                id(external_funcs),
                len(external_funcs),
                id(nested_names),
                len(nested_names),
                id(protocol_defaults),
                len(protocol_defaults),
                id(module_globals),
                len(module_globals),
                id(legacy_targets),
                len(legacy_targets),
                id(vref_methods),
                len(vref_methods),
                id(vref_reachable),
                len(vref_reachable),
                id(vref_clean_params),
                len(vref_clean_params),
                id(class_callable_storage),
                len(class_callable_storage),
                tuple(host._force_legacy_callable_value_stack),
                frozenset(host._by_ref_capture_names),
                host._capture_parameter_modes,
            )
        )


def _initial_try_callable_context(
    host: FunctionLoweringHost,
    hir_function: HirFunction | None,
) -> TryCallableContext:
    """Build the entry callable storage proof context from function parameters."""

    return TryCallableContext(
        clean_callable_names=host._clean_callable_param_names(hir_function),
        clean_callable_list_names=host._clean_callable_list_param_names(hir_function),
        clean_callable_dict_names=host._clean_callable_dict_param_names(hir_function),
        clean_callable_set_names=host._clean_callable_set_param_names(hir_function),
        clean_callable_tuple_names=host._clean_callable_tuple_param_names(hir_function),
        clean_callable_array_names=host._clean_callable_array_param_names(hir_function),
        clean_callable_list_iterator_names=set(),
        clean_callable_set_iterator_names=set(),
        clean_callable_tuple_iterator_names=set(),
        clean_callable_array_iterator_names=set(),
        clean_callable_dict_view_iterator_names=set(),
        legacy_callable_boundary_names=(
            host._legacy_callable_boundary_param_names(hir_function)
        ),
    )


class _PreTryCallableContextMemo:
    """Memoize single-pass pre-try callable context indices per HIR function."""

    __slots__: tuple[str, ...] = ("_indices", "_stamp")

    def __init__(self) -> None:
        self._stamp: _HostCallableEnvStamp | None = None
        self._indices: dict[int, FunctionTryCallableContextIndex] = {}

    def context_before_try(
        self,
        host: FunctionLoweringHost,
        target: HirTry,
        hir_function: HirFunction,
    ) -> CleanCallableAnalysisContext:
        """Return a fresh mutable pre-try callable context for ``target``."""

        stamp = _HostCallableEnvStamp.from_host(host)
        if self._stamp != stamp:
            self._indices.clear()
            self._stamp = stamp
        function_key = id(hir_function)
        index = self._indices.get(function_key)
        if index is None or not index.matches_function(hir_function):
            flow_host = cast(ExceptionFlowHost, cast(object, host))
            initial_context = _initial_try_callable_context(host, hir_function)
            index = index_try_callable_contexts_in_body(
                flow_host,
                hir_function,
                initial_context,
            )
            self._indices[function_key] = index
        return index.context_before(target)


class ExceptionTryCallableContextMixin:
    """Maintain the set of callable storage proven safe before entering the target try."""

    _pre_try_callable_context_memo: _PreTryCallableContextMemo | None = None

    def _ensure_pre_try_callable_context_memo(self) -> _PreTryCallableContextMemo:
        """Return the instance-owned pre-try context memo, initializing it on first use."""

        memo = self._pre_try_callable_context_memo
        if memo is None:
            memo = _PreTryCallableContextMemo()
            self._pre_try_callable_context_memo = memo
        return memo

    def _update_try_callable_context_for_stmt(
        self: ExceptionFlowHost,
        stmt: HirStatement,
        context: TryCallableContext,
        current_function: HirFunction | None,
    ) -> None:
        """Update pre-try path callable storage proofs following linear execution semantics."""

        if isinstance(stmt, HirFor):
            self._update_try_callable_loop_context(stmt, context)
            return
        if isinstance(stmt, HirVarDecl):
            self._update_try_callable_decl_context(stmt, context)
            return
        if isinstance(stmt, HirAssign):
            self._update_try_callable_assignment_context(
                stmt, context, current_function
            )

    def _update_try_callable_loop_context(
        self: ExceptionFlowHost,
        stmt: HirFor,
        context: TryCallableContext,
    ) -> None:
        """Add the proven storage form of a for target to the current path."""

        callable_names = context.clean_callable_names
        list_names = context.clean_callable_list_names
        dict_names = context.clean_callable_dict_names
        set_names = context.clean_callable_set_names
        tuple_names = context.clean_callable_tuple_names
        array_names = context.clean_callable_array_names
        list_iterator_names = context.clean_callable_list_iterator_names
        set_iterator_names = context.clean_callable_set_iterator_names
        tuple_iterator_names = context.clean_callable_tuple_iterator_names
        array_iterator_names = context.clean_callable_array_iterator_names
        dict_view_iterator_names = context.clean_callable_dict_view_iterator_names
        callable_names.update(
            self._clean_callable_targets_from_list_loop(
                stmt,
                list_names,
                tuple_names,
                dict_names,
            )
        )
        dict_names.update(
            self._clean_callable_dict_targets_from_list_loop(
                stmt,
                list_names,
                tuple_names,
                dict_names,
            )
        )
        callable_names.update(
            self._clean_callable_targets_from_dict_view_loop(stmt, dict_names)
        )
        list_names.update(
            self._clean_callable_list_targets_from_dict_view_loop(stmt, dict_names)
        )
        dict_names.update(
            self._clean_callable_dict_targets_from_dict_view_loop(stmt, dict_names)
        )
        tuple_names.update(
            self._clean_callable_tuple_targets_from_dict_items_loop(stmt, dict_names)
        )
        callable_names.update(
            self._clean_callable_targets_from_set_loop(stmt, set_names)
        )
        callable_names.update(
            self._clean_callable_targets_from_set_iterator_loop(
                stmt, set_iterator_names
            )
        )
        callable_names.update(
            self._clean_callable_targets_from_tuple_loop(stmt, tuple_names)
        )
        callable_names.update(
            self._clean_callable_targets_from_array_loop(stmt, array_names)
        )
        callable_names.update(
            self._clean_callable_targets_from_list_iterator_loop(
                stmt, list_iterator_names
            )
        )
        list_names.update(
            self._clean_callable_list_targets_from_list_iterator_loop(
                stmt, list_iterator_names
            )
        )
        dict_names.update(
            self._clean_callable_dict_targets_from_list_iterator_loop(
                stmt, list_iterator_names
            )
        )
        callable_names.update(
            self._clean_callable_targets_from_tuple_iterator_loop(
                stmt,
                tuple_names,
                tuple_iterator_names,
            )
        )
        callable_names.update(
            self._clean_callable_targets_from_array_iterator_loop(
                stmt,
                array_names,
                array_iterator_names,
            )
        )
        callable_names.update(
            self._clean_callable_targets_from_dict_view_iterator_loop(
                stmt,
                dict_names,
                dict_view_iterator_names,
            )
        )
        list_names.update(
            self._clean_callable_list_targets_from_dict_view_iterator_loop(
                stmt,
                dict_names,
                dict_view_iterator_names,
            )
        )
        dict_names.update(
            self._clean_callable_dict_targets_from_dict_view_iterator_loop(
                stmt,
                dict_names,
                dict_view_iterator_names,
            )
        )
        tuple_names.update(
            self._clean_callable_tuple_targets_from_dict_items_iterator_loop(
                stmt,
                dict_names,
                dict_view_iterator_names,
            )
        )

    def _update_try_callable_decl_context(
        self: ExceptionFlowHost,
        stmt: HirVarDecl,
        context: TryCallableContext,
    ) -> None:
        """Establish or clear the storage proof for a variable declaration based on its initializer."""

        callable_names = context.clean_callable_names
        list_names = context.clean_callable_list_names
        dict_names = context.clean_callable_dict_names
        set_names = context.clean_callable_set_names
        tuple_names = context.clean_callable_tuple_names
        array_names = context.clean_callable_array_names
        list_iterator_names = context.clean_callable_list_iterator_names
        set_iterator_names = context.clean_callable_set_iterator_names
        tuple_iterator_names = context.clean_callable_tuple_iterator_names
        array_iterator_names = context.clean_callable_array_iterator_names
        dict_view_iterator_names = context.clean_callable_dict_view_iterator_names
        legacy_names = context.legacy_callable_boundary_names
        declared_type = stmt.type_annotation or stmt.resolved_type
        if self._list_decl_uses_clean_callable_storage(
            stmt,
            callable_names,
            clean_list_names=list_names,
            clean_tuple_names=tuple_names,
            clean_dict_names=dict_names,
        ):
            list_names.add(stmt.name)
        else:
            list_names.discard(stmt.name)
        if self._dict_decl_uses_clean_callable_storage(
            stmt,
            callable_names,
            clean_list_names=list_names,
            clean_dict_names=dict_names,
            clean_tuple_names=tuple_names,
        ):
            dict_names.add(stmt.name)
        else:
            dict_names.discard(stmt.name)
        if self._set_decl_uses_clean_callable_storage(stmt, callable_names, set_names):
            set_names.add(stmt.name)
        else:
            set_names.discard(stmt.name)
        if self._tuple_decl_uses_clean_callable_storage(
            stmt,
            callable_names,
            tuple_names,
            clean_list_names=list_names,
            clean_dict_names=dict_names,
        ):
            tuple_names.add(stmt.name)
        else:
            tuple_names.discard(stmt.name)
        if self._array_decl_uses_clean_callable_storage(
            stmt, callable_names, array_names
        ):
            array_names.add(stmt.name)
        else:
            array_names.discard(stmt.name)
        if isinstance(self._canonical_type(declared_type), HirFuncType):
            if self._expr_is_clean_callable_value_or_storage_element(
                stmt.initializer,
                clean_callable_names=callable_names,
                clean_callable_list_names=list_names,
                clean_callable_dict_names=dict_names,
                clean_callable_tuple_names=tuple_names,
                clean_callable_array_names=array_names,
            ):
                callable_names.add(stmt.name)
            else:
                callable_names.discard(stmt.name)
            if self._expr_is_legacy_callable_boundary_source(stmt.initializer):
                legacy_names.add(stmt.name)
            else:
                legacy_names.discard(stmt.name)
        if self._tuple_iterator_decl_uses_clean_callable_storage(
            stmt,
            tuple_names,
            tuple_iterator_names,
        ):
            tuple_iterator_names.add(stmt.name)
        else:
            tuple_iterator_names.discard(stmt.name)
        if self._array_iterator_decl_uses_clean_callable_storage(
            stmt,
            array_names,
            array_iterator_names,
        ):
            array_iterator_names.add(stmt.name)
        else:
            array_iterator_names.discard(stmt.name)
        if self._list_iterator_decl_uses_clean_callable_storage(
            stmt,
            list_names,
            list_iterator_names,
            dict_names,
            tuple_names,
        ):
            list_iterator_names.add(stmt.name)
        else:
            list_iterator_names.discard(stmt.name)
        if self._set_iterator_decl_uses_clean_callable_storage(
            stmt,
            set_names,
            set_iterator_names,
        ):
            set_iterator_names.add(stmt.name)
        else:
            set_iterator_names.discard(stmt.name)
        if self._dict_view_iterator_decl_uses_clean_callable_storage(
            stmt,
            dict_names,
            dict_view_iterator_names,
        ):
            dict_view_iterator_names.add(stmt.name)
        else:
            dict_view_iterator_names.discard(stmt.name)

    def _update_try_callable_assignment_context(
        self: ExceptionFlowHost,
        stmt: HirAssign,
        context: TryCallableContext,
        current_function: HirFunction | None,
    ) -> None:
        """Update existing storage and iterator proofs according to the assignment target type."""

        callable_names = context.clean_callable_names
        list_names = context.clean_callable_list_names
        dict_names = context.clean_callable_dict_names
        set_names = context.clean_callable_set_names
        tuple_names = context.clean_callable_tuple_names
        array_names = context.clean_callable_array_names
        list_iterator_names = context.clean_callable_list_iterator_names
        set_iterator_names = context.clean_callable_set_iterator_names
        tuple_iterator_names = context.clean_callable_tuple_iterator_names
        array_iterator_names = context.clean_callable_array_iterator_names
        dict_view_iterator_names = context.clean_callable_dict_view_iterator_names
        legacy_names = context.legacy_callable_boundary_names
        target_name = stmt.target.name if isinstance(stmt.target, HirNameRef) else None
        target_type = (
            self._canonical_type(
                self._runtime_callable_assignment_target_type(
                    stmt.target, current_function
                )
            )
            if target_name is not None
            else None
        )
        if target_name is not None and isinstance(target_type, HirFuncType):
            if self._expr_is_legacy_callable_boundary_source(stmt.value):
                legacy_names.add(target_name)
            else:
                legacy_names.discard(target_name)
        if (
            target_name in callable_names
            and not self._expr_is_clean_callable_value_or_storage_element(
                stmt.value,
                clean_callable_names=callable_names,
                clean_callable_list_names=list_names,
                clean_callable_dict_names=dict_names,
                clean_callable_tuple_names=tuple_names,
                clean_callable_array_names=array_names,
            )
        ):
            callable_names.discard(target_name)
        if target_name in list_names and not self._expr_is_clean_callable_list_value(
            stmt.value,
            callable_names,
            list_names,
            tuple_names,
            dict_names,
        ):
            list_names.discard(target_name)
        if target_name in dict_names and not self._expr_is_clean_callable_dict_value(
            stmt.value,
            callable_names,
            dict_names,
            tuple_names,
            list_names,
        ):
            dict_names.discard(target_name)
        if target_name in set_names and not self._expr_is_clean_callable_set_value(
            stmt.value,
            callable_names,
            set_names,
        ):
            set_names.discard(target_name)
        if target_name in tuple_names and not self._expr_is_clean_callable_tuple_value(
            stmt.value,
            callable_names,
            tuple_names,
            clean_list_names=list_names,
            clean_dict_names=dict_names,
        ):
            tuple_names.discard(target_name)
        if target_name in array_names and not self._expr_is_clean_callable_array_value(
            stmt.value,
            callable_names,
            array_names,
        ):
            array_names.discard(target_name)
        iterator_type = (
            self._canonical_type(
                self._runtime_callable_assignment_target_type(stmt.target, None)
            )
            if target_name is not None
            else None
        )
        if target_name is not None and self._is_list_iterator_type(iterator_type):
            if self._expr_is_clean_callable_list_iterator_value(
                stmt.value,
                list_names,
                list_iterator_names,
                dict_names,
                tuple_names,
            ):
                list_iterator_names.add(target_name)
            else:
                list_iterator_names.discard(target_name)
        if target_name is not None and self._is_set_iterator_type(iterator_type):
            if self._expr_is_clean_callable_set_iterator_value(
                stmt.value,
                set_names,
                set_iterator_names,
            ):
                set_iterator_names.add(target_name)
            else:
                set_iterator_names.discard(target_name)
        if target_name is not None and self._is_tuple_iterator_type(iterator_type):
            if self._expr_is_clean_callable_tuple_iterator_value(
                stmt.value,
                tuple_names,
                tuple_iterator_names,
            ):
                tuple_iterator_names.add(target_name)
            else:
                tuple_iterator_names.discard(target_name)
        if target_name is not None and self._is_array_iterator_type(iterator_type):
            if self._expr_is_clean_callable_array_iterator_value(
                stmt.value,
                array_names,
                array_iterator_names,
            ):
                array_iterator_names.add(target_name)
            else:
                array_iterator_names.discard(target_name)
        if target_name is not None and self._is_dict_view_iterator_type(iterator_type):
            if self._expr_is_clean_callable_dict_view_iterator_value(
                stmt.value,
                dict_names,
                dict_view_iterator_names,
            ):
                dict_view_iterator_names.add(target_name)
            else:
                dict_view_iterator_names.discard(target_name)

    def _find_try_callable_context_in_body(
        self: ExceptionFlowHost,
        body: list[HirStatement],
        target: HirTry,
        context: TryCallableContext,
        current_function: HirFunction | None,
    ) -> TryCallableContext | None:
        """Locate ``target`` along control flow and return the path state before entering it."""
        return find_try_callable_context_in_body(
            self,
            body,
            target,
            context,
            current_function,
        )

    def _clean_callable_context_before_try(
        self: FunctionLoweringHost,
        target: HirTry,
        current_function: HirFunction | MirFunction | None,
    ) -> CleanCallableAnalysisContext:
        """Return the callable storage proofs before entering the target try."""

        hir_function = (
            current_function if isinstance(current_function, HirFunction) else None
        )
        if hir_function is None:
            return _initial_try_callable_context(self, None).as_support_kwargs()
        owner: object = self
        if isinstance(owner, ExceptionTryCallableContextMixin) and isinstance(
            owner, MirLoweringSessionFacade
        ):
            return owner._ensure_pre_try_callable_context_memo().context_before_try(
                self,
                target,
                hir_function,
            )
        context = _initial_try_callable_context(self, hir_function)
        found = find_try_callable_context_in_body(
            cast(ExceptionFlowHost, cast(object, self)),
            hir_function.body,
            target,
            context,
            hir_function,
        )
        return (found or context).as_support_kwargs()
