"""Expression scanning for function callable storage."""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableExpressionScanMixin"]

from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirRefExpr,
    HirRefType,
    HirType,
    HirVariantConsExpr,
    HirVrefType,
)
from cyc.hir.type_identity import std_container_type_args
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.function_contract import (
    LegacyCallableScanContext as _LegacyCallableScanContext,
)
from cyc.mir.function_contract import LegacyCallableStorageTargetCollection
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableExpressionScanMixin:
    """Encapsulate MIR lowering behavior related to callable_storage_analysis."""

    def _collect_legacy_callable_storage_target_names_from_dict(
        self: FunctionLoweringHost,
        expr: HirDictLiteral,
        collection: LegacyCallableStorageTargetCollection,
        context: _LegacyCallableScanContext,
    ) -> None:
        """Scan dict literals using separate storage constraints for keys and values."""

        dict_args = std_container_type_args(
            context.expected_type, self._classes, "dict"
        )
        key_expected = (
            dict_args[0] if dict_args is not None and len(dict_args) == 2 else None
        )
        value_expected = (
            dict_args[1] if dict_args is not None and len(dict_args) == 2 else None
        )
        value_allows_clean = context.field_pointer_allows_clean_callable("__values")
        for key, value in expr.entries:
            self._collect_legacy_callable_storage_target_names_from_expr(
                key,
                collection,
                expected_type=key_expected,
                allow_clean_callable=False,
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                value,
                collection,
                expected_type=value_expected,
                allow_clean_callable=value_allows_clean,
            )

    def _collect_legacy_callable_storage_target_names_from_variant(
        self: FunctionLoweringHost,
        expr: HirVariantConsExpr,
        collection: LegacyCallableStorageTargetCollection,
        context: _LegacyCallableScanContext,
    ) -> None:
        """Propagate the type and child ABI for the selected variant member."""

        selected_index = (expr).selected_index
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
            collection,
            expected_type=member_expected,
            allow_clean_callable=allow_clean_callable,
        )

    def _collect_legacy_callable_storage_target_names_from_reference(
        self: FunctionLoweringHost,
        expr: HirRefExpr | HirCrefExpr,
        collection: LegacyCallableStorageTargetCollection,
        context: _LegacyCallableScanContext,
    ) -> None:
        """Propagate the inner type and ABI of ref/cref storage to the target expression."""

        target_expected = (
            context.expected_type.inner
            if isinstance(context.expected_type, (HirRefType, HirCrefType))
            else None
        )
        self._collect_legacy_callable_storage_target_names_from_expr(
            expr.target,
            collection,
            expected_type=target_expected,
            allow_clean_callable=context.child_allows_clean_callable("ref", 0),
        )

    def _collect_legacy_callable_storage_target_names_from_cref_load(
        self: FunctionLoweringHost,
        expr: HirCrefLoadExpr,
        collection: LegacyCallableStorageTargetCollection,
        context: _LegacyCallableScanContext,
    ) -> None:
        """Restore a cref load result constraint back to the source cref storage constraint."""

        source_expected = (
            HirCrefType(inner=context.expected_type)
            if context.expected_type is not None
            else None
        )
        self._collect_legacy_callable_storage_target_names_from_expr(
            expr.source,
            collection,
            expected_type=source_expected,
            allow_clean_callable=(
                context.storage_abi is not None
                and context.storage_abi.has_clean_callable()
            ),
        )

    def _collect_legacy_callable_storage_target_names_from_sequence(
        self: FunctionLoweringHost,
        elements: list[HirExpression],
        collection: LegacyCallableStorageTargetCollection,
        *,
        element_expected: HirType | None,
        allow_clean_callable: bool,
    ) -> None:
        """Recursively scan a list, set, or array literal using the same element ABI."""

        for element in elements:
            self._collect_legacy_callable_storage_target_names_from_expr(
                element,
                collection,
                expected_type=element_expected,
                allow_clean_callable=allow_clean_callable,
            )

    def _collect_legacy_callable_storage_target_names_from_call(
        self: FunctionLoweringHost,
        expr: HirCall,
        collection: LegacyCallableStorageTargetCollection,
    ) -> None:
        if self._collect_legacy_callable_storage_target_names_from_vref_call(
            expr, collection
        ):
            return
        targets = self._call_target_functions(expr)
        target_skip_self: list[tuple[HirFunction, bool]] = [
            (target, False) for target in targets
        ]
        if not target_skip_self:
            resolved = self._resolved_constructor_for_call(expr)
            if isinstance(resolved, HirFunction):
                target_skip_self.append((resolved, True))
        if not target_skip_self:
            return
        for resolved, skip_self in target_skip_self:
            self._collect_legacy_callable_storage_target_names_from_call_target(
                expr,
                collection,
                resolved,
                skip_self=skip_self,
            )

    def _collect_legacy_callable_storage_target_names_from_call_target(
        self: FunctionLoweringHost,
        expr: HirCall,
        collection: LegacyCallableStorageTargetCollection,
        resolved: HirFunction,
        *,
        skip_self: bool = False,
    ) -> None:
        allow_clean_callable = self._call_site_uses_clean_value_param_abi(resolved)
        params = [
            param
            for param in (resolved).params
            if not (param).is_args and not (param).is_kwargs
        ]
        receiver_offset = (
            1
            if (
                params
                and (params[0]).name == "self"
                and (skip_self or len(params) == len(expr.args) + 1)
            )
            else 0
        )
        supplied_param_indices: set[int] = set()
        for index, arg in enumerate(expr.args):
            param_index = index + receiver_offset
            supplied_param_indices.add(param_index)
            expected = (
                params[param_index].type_annotation
                or (params[param_index]).resolved_type
                if param_index < len(params)
                else None
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                collection,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            expected = next(
                (
                    param.type_annotation or (param).resolved_type
                    for param in params
                    if param.name == name
                ),
                None,
            )
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                collection,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        for param_index, param in enumerate(params):
            if param_index in supplied_param_indices or param.name in kwargs:
                continue
            if param.default is None:
                continue
            expected = param.type_annotation or (param).resolved_type
            self._collect_legacy_callable_storage_target_names_from_expr(
                param.default,
                collection,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )

    def _collect_legacy_callable_storage_target_names_from_vref_call(
        self: FunctionLoweringHost,
        expr: HirCall,
        collection: LegacyCallableStorageTargetCollection,
    ) -> bool:
        callee = (expr).callee
        if not isinstance(callee, HirAttr):
            return False
        receiver_type = self._canonical_type((callee.obj).resolved_type)
        if not isinstance(receiver_type, HirVrefType):
            return False
        method = (expr).resolved_func
        if not isinstance(method, HirFunction):
            return True
        params = [
            param
            for param in (method).params
            if not (param).is_args and not (param).is_kwargs
        ]
        receiver_offset = 1 if params and (params[0]).name == "self" else 0
        supplied_param_indices: set[int] = set()
        for index, arg in enumerate(expr.args):
            param_index = index + receiver_offset
            supplied_param_indices.add(param_index)
            expected = (
                params[param_index].type_annotation
                or (params[param_index]).resolved_type
                if param_index < len(params)
                else None
            )
            allow_clean_callable = self._vref_dynamic_call_can_use_clean_abi(
                expr
            ) and self._vref_method_param_uses_clean_callable_abi(method, param_index)
            self._collect_legacy_callable_storage_target_names_from_expr(
                arg,
                collection,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        kwargs = expr.kwargs or {}
        for name, arg in kwargs.items():
            expected = next(
                (
                    (index, param.type_annotation or (param).resolved_type)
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
                collection,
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
            expected = param.type_annotation or (param).resolved_type
            allow_clean_callable = self._vref_dynamic_call_can_use_clean_abi(
                expr
            ) and self._vref_method_param_uses_clean_callable_abi(method, param_index)
            self._collect_legacy_callable_storage_target_names_from_expr(
                param.default,
                collection,
                expected_type=expected,
                allow_clean_callable=allow_clean_callable,
            )
        return True
