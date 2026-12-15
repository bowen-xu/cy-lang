"""MIR lowering for list/dict and constructor-like expressions."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, cast, override

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirDictLiteral,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListLiteral,
    HirListType,
    HirNewExpr,
    HirRefExpr,
    HirSetLiteral,
    HirTupleLiteral,
    HirType,
    HirUnsafeCastExpr,
    HirVariantConsExpr,
    HirVrefExpr,
)
from cyc.hir.type_identity import semantic_types_equal
from cyc.mir.constructor_expression_contract import DictLiteralMetadata
from cyc.mir.constructor_expression_host import ConstructorExpressionHost
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode
from cyc.mir.std_container_literals import (
    lower_std_container_literal_expr,
    std_container_class_for_literal,
)

if TYPE_CHECKING:
    _ConstructorExpressionHostBase = ConstructorExpressionHost
else:
    class _ConstructorExpressionHostBase:
        pass

__all__: list[str] = ["ConstructorContainerLiteralMixin"]


class ConstructorContainerLiteralMixin(_ConstructorExpressionHostBase, ABC):
    """Dispatch constructor-like expressions and lower list/dict literals."""

    def _lower_constructor_expr(
        self: ConstructorExpressionHost,
        expr: HirExpression,
    ) -> tuple[MirVar, HirType | None] | None:
        """Dispatch a constructor-like HIR node to its corresponding lowering path."""

        if isinstance(expr, HirTupleLiteral):
            return self._lower_tuple_literal(expr)
        if isinstance(expr, HirListLiteral):
            return self._lower_list_literal(expr)
        if isinstance(expr, HirDictLiteral):
            return self._lower_dict_literal(expr)
        if isinstance(expr, HirSetLiteral):
            return self._lower_set_literal(expr)
        if isinstance(expr, HirArrayConsExpr):
            return self._lower_array_constructor(expr)
        if isinstance(expr, HirVariantConsExpr):
            return self._lower_variant_constructor(expr)
        if isinstance(expr, HirRefExpr):
            return self._lower_ref_constructor(expr)
        if isinstance(expr, HirCrefExpr):
            return self._lower_cref_constructor(expr)
        if isinstance(expr, HirCrefLoadExpr):
            return self._lower_cref_load(expr)
        if isinstance(expr, HirVrefExpr):
            return self._lower_vref_constructor(expr)
        if isinstance(expr, HirUnsafeCastExpr):
            return self._lower_unsafe_cast(expr)
        if isinstance(expr, HirNewExpr):
            return self._lower_new_expr(expr)
        return None

    @override
    def _lower_list_literal(
        self: ConstructorExpressionHost,
        expr: HirListLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """Lower a list literal and finalize recursive callable metadata before emitting LIST_NEW."""

        list_type = self._canonical_type(expr.resolved_type)
        full_host = cast(FunctionLoweringHost, cast(object, self))
        std_list_cls = std_container_class_for_literal(
            full_host._classes, list_type, expr
        )
        if std_list_cls is not None:
            return lower_std_container_literal_expr(full_host, expr, std_list_cls)
        expected_stack = self._expected_clean_container_type_stack
        expected_type = (
            self._canonical_type(expected_stack[-1]) if expected_stack else None
        )
        if isinstance(expected_type, HirListType) and semantic_types_equal(
            expected_type,
            list_type,
        ):
            list_type = expected_type
        if not isinstance(list_type, HirListType):
            raise TypeError(f"Expected list type, got {list_type}")
        values: list[MirVar] = []
        force_legacy_callable = self._force_legacy_callable_value_active()
        list_storage_abi = (
            self._literal_callable_storage_abi(expr, list_type)
            if not force_legacy_callable
            else None
        )
        element_storage_abi = self._list_element_callable_storage_abi(
            None,
            list_storage_abi,
        )

        # 1. Static element type and literal shape jointly determine clean ABI candidates.
        metadata = self._build_list_literal_metadata(
            expr,
            list_type,
            force_legacy_callable=force_legacy_callable,
        )

        # 2. All elements must be lowered in source order within the same candidate context.
        for element in expr.elements:
            element_var, _ = self._lower_expr_with_callable_abi_context(
                element,
                expected_type=list_type.inner,
                allow_clean_callable=metadata.allows_clean_lowering(
                    element_storage_abi
                ),
            )
            values.append(element_var)

        # 3. Once actual MIR values agree, emit stable fields together with LIST_NEW.
        self._reconcile_list_literal_metadata(metadata, values, list_type)
        list_metadata = self._project_list_element_callable_metadata(
            None,
            list_storage_abi,
        )
        list_metadata = self._merge_callable_storage_metadata(
            list_metadata,
            metadata.as_legacy_fields(),
        )
        list_var = self._current_func.new_var("list")
        list_var.type = expr.resolved_type
        list_var.callable_storage_abi = list_storage_abi
        self._apply_projected_callable_storage_metadata(
            list_var,
            list_type,
            list_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.LIST_NEW,
                dest=list_var,
                rhs=MirOperand(
                    kind="const",
                    value={
                        "elem_type": list_type.inner,
                        "values": values,
                        **list_metadata,
                        "callable_storage_abi": list_storage_abi,
                    },
                ),
            )
        )
        list_var.mark_cleanup_resource_owned("list")
        return list_var, expr.resolved_type

    @override
    def _lower_dict_literal(
        self: ConstructorExpressionHost,
        expr: HirDictLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """Lower a dict literal and finalize value callable metadata before emitting DICT_NEW."""

        dict_type = self._canonical_type(expr.resolved_type)
        full_host = cast(FunctionLoweringHost, cast(object, self))
        std_dict_cls = std_container_class_for_literal(
            full_host._classes, dict_type, expr
        )
        if std_dict_cls is not None:
            return lower_std_container_literal_expr(full_host, expr, std_dict_cls)
        expected_stack = self._expected_clean_container_type_stack
        expected_type = (
            self._canonical_type(expected_stack[-1]) if expected_stack else None
        )
        if isinstance(expected_type, HirDictType) and semantic_types_equal(
            expected_type,
            dict_type,
        ):
            dict_type = expected_type
        if not isinstance(dict_type, HirDictType):
            raise TypeError(f"Expected dict type, got {dict_type}")
        entries: list[tuple[MirVar, MirVar]] = []
        force_legacy_callable = self._force_legacy_callable_value_active()
        expected_storage_abi = (
            self._literal_callable_storage_abi(expr, dict_type)
            if not force_legacy_callable
            else None
        )
        expected_value_storage_abi = self._dict_value_callable_storage_abi(
            None,
            expected_storage_abi,
        )

        # 1. Determine allowed clean ABI candidates from static value type and literal shape.
        metadata = self._build_dict_literal_metadata(
            expr,
            dict_type,
            force_legacy_callable=force_legacy_callable,
        )

        # 2. Disallow callable context for keys; lower values sequentially in allowed candidate contexts.
        for key, value in expr.entries:
            key_var, _ = self._lower_expr_with_callable_abi_context(
                key,
                expected_type=dict_type.key,
                allow_clean_callable=False,
            )
            value_var, _ = self._lower_expr_with_callable_abi_context(
                value,
                expected_type=dict_type.value,
                allow_clean_callable=metadata.allows_clean_lowering(
                    expected_value_storage_abi
                ),
            )
            entries.append((key_var, value_var))

        # 3. Verify consensus against actual MIR values, then attach stable fields to DICT_NEW.
        self._reconcile_dict_literal_metadata(metadata, entries, dict_type)
        dict_storage_abi = (
            self._literal_callable_storage_abi(expr, dict_type)
            if not force_legacy_callable
            else None
        )
        dict_metadata = self._project_dict_value_callable_metadata(
            None,
            dict_storage_abi,
        )
        dict_metadata = self._merge_callable_storage_metadata(
            dict_metadata,
            metadata.as_legacy_fields(),
        )
        dict_var = self._current_func.new_var("dict")
        dict_var.type = expr.resolved_type
        dict_var.callable_storage_abi = dict_storage_abi
        self._apply_projected_callable_storage_metadata(
            dict_var,
            dict_type,
            dict_metadata,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.DICT_NEW,
                dest=dict_var,
                rhs=MirOperand(
                    kind="const",
                    value={
                        "key_type": dict_type.key,
                        "value_type": dict_type.value,
                        "entries": entries,
                        **dict_metadata,
                        "callable_storage_abi": dict_storage_abi,
                    },
                ),
            )
        )
        dict_var.mark_cleanup_resource_owned("dict")
        return dict_var, expr.resolved_type

    @override
    def _build_dict_literal_metadata(
        self: ConstructorExpressionHost,
        expr: HirDictLiteral,
        dict_type: HirDictType,
        *,
        force_legacy_callable: bool,
    ) -> DictLiteralMetadata:
        """Build candidates from the static value type and prune by the actual literal shape."""

        metadata = DictLiteralMetadata(
            allows_direct_callable=(
                not force_legacy_callable
                and isinstance(self._canonical_type(dict_type.value), HirFuncType)
            ),
            value_list_element_callable_abi=(
                None
                if force_legacy_callable
                else self._dict_value_list_elem_callable_abi_for_clean_signature(
                    dict_type
                )
            ),
            value_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._dict_value_tuple_callable_abis_for_clean_signature(dict_type)
            ),
            value_tuple_element_list_element_callable_abis=(
                None
                if force_legacy_callable
                else self._dict_value_tuple_list_elem_callable_abis_for_clean_signature(
                    dict_type
                )
            ),
            value_tuple_element_tuple_element_callable_abis=(
                None
                if force_legacy_callable
                else self._dict_value_tuple_tuple_elem_callable_abis_for_clean_signature(
                    dict_type
                )
            ),
            value_tuple_element_dict_value_callable_abis=(
                None
                if force_legacy_callable
                else self._dict_value_tuple_dict_value_callable_abis_for_clean_signature(
                    dict_type
                )
            ),
        )
        if not expr.entries:
            return metadata

        if (
            metadata.value_tuple_element_callable_abis is not None
            and not self._dict_literal_values_support_clean_tuple_callable_abis(
                expr,
                dict_type,
            )
        ):
            metadata.value_tuple_element_callable_abis = None
        if (
            metadata.value_tuple_element_list_element_callable_abis is not None
            and not self._dict_literal_values_support_clean_tuple_list_elem_callable_abis(
                expr,
                dict_type,
            )
        ):
            metadata.value_tuple_element_list_element_callable_abis = None
        if (
            metadata.value_tuple_element_tuple_element_callable_abis is not None
            and not self._dict_literal_values_support_clean_tuple_tuple_elem_callable_abis(
                expr,
                dict_type,
            )
        ):
            metadata.value_tuple_element_tuple_element_callable_abis = None
        if (
            metadata.value_tuple_element_dict_value_callable_abis is not None
            and not self._dict_literal_values_support_clean_tuple_dict_value_callable_abis(
                expr,
                dict_type,
            )
        ):
            metadata.value_tuple_element_dict_value_callable_abis = None
        return metadata
