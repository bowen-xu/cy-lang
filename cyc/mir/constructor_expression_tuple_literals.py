"""MIR lowering and callable metadata propagation for tuple literals."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, override

from cyc.hir.nodes import HirTupleLiteral, HirTupleType, HirType
from cyc.hir.type_identity import semantic_types_equal
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.constructor_expression_host import ConstructorExpressionHost
from cyc.mir.expression_helper_contract import (
    CallableStorageMetadata,
    callable_storage_metadata_for_abi,
)
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

if TYPE_CHECKING:
    _ConstructorExpressionHostBase = ConstructorExpressionHost
else:
    class _ConstructorExpressionHostBase:
        pass

__all__: list[str] = ["ConstructorTupleLiteralMixin"]


class ConstructorTupleLiteralMixin(_ConstructorExpressionHostBase, ABC):
    """Lower tuple literals and propagate recursive callable metadata by element position."""

    @override
    def _lower_tuple_literal(
        self: ConstructorExpressionHost,
        expr: HirTupleLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """Lower a tuple literal and propagate recursive callable metadata by element position."""

        mir_function = self._current_func
        tuple_type = self._canonical_type(expr.resolved_type)
        expected_stack = self._expected_clean_container_type_stack
        expected_type = (
            self._canonical_type(expected_stack[-1]) if expected_stack else None
        )
        if isinstance(expected_type, HirTupleType) and semantic_types_equal(
            expected_type,
            tuple_type,
        ):
            tuple_type = expected_type
        force_legacy_callable = self._force_legacy_callable_value_active()
        tuple_storage_abi, tuple_metadata = self._prepare_tuple_literal_metadata(
            expr,
            tuple_type,
            force_legacy_callable,
        )

        # 2. The tuple itself is an address value; this temporary assumes ownership of elements requiring destruction.
        tuple_var = mir_function.new_var("tuple")
        tuple_var.type = expr.resolved_type
        tuple_var.callable_storage_abi = tuple_storage_abi
        self._apply_projected_callable_storage_metadata(
            tuple_var,
            tuple_type,
            tuple_metadata,
        )
        tuple_var.mark_as_address_value()
        if self._tuple_needs_cleanup(expr.resolved_type):
            tuple_var.mark_tuple_environment_owned(True)
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=tuple_var)
        )
        self._lower_tuple_literal_elements(
            expr,
            tuple_var,
            tuple_storage_abi,
            tuple_metadata,
        )
        return tuple_var, expr.resolved_type

    @override
    def _prepare_tuple_literal_metadata(
        self: ConstructorExpressionHost,
        expr: HirTupleLiteral,
        tuple_type: HirType | None,
        force_legacy_callable: bool,
    ) -> tuple[CallableStorageAbi | None, CallableStorageMetadata]:
        """Project the callable ABI of a tuple literal and narrow it by actual element capabilities."""
        # 1. Project each layer of callable ABI from the static tuple type, then narrow with the actual literal shape.
        tuple_element_callable_abis = (
            self._tuple_literal_callable_abis(expr, tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        tuple_element_list_element_callable_abis = (
            self._tuple_type_list_elem_callable_abis_for_clean_signature(tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        tuple_element_tuple_element_callable_abis = (
            self._tuple_type_tuple_elem_callable_abis_for_clean_signature(tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        tuple_element_dict_value_callable_abis = (
            self._tuple_type_dict_value_callable_abis_for_clean_signature(tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        tuple_element_ref_inner_callable_abis = (
            self._tuple_type_ref_inner_callable_abis_for_clean_signature(tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        expected_tuple_stack = self._expected_tuple_elem_callable_abis_stack
        if expected_tuple_stack and not force_legacy_callable:
            expected_tuple_abis = expected_tuple_stack[-1]
            if self._tuple_literal_supports_clean_callable_abis(
                expr,
                tuple_type,
                expected_tuple_abis,
            ):
                tuple_element_callable_abis = expected_tuple_abis
            else:
                tuple_element_callable_abis = None
        if (
            tuple_element_list_element_callable_abis is not None
            and not self._tuple_literal_supports_clean_list_elem_callable_abis(
                expr,
                tuple_type,
                tuple_element_list_element_callable_abis,
            )
        ):
            tuple_element_list_element_callable_abis = None
        if (
            tuple_element_tuple_element_callable_abis is not None
            and not self._tuple_literal_supports_clean_tuple_elem_callable_abis(
                expr,
                tuple_type,
                tuple_element_tuple_element_callable_abis,
            )
        ):
            tuple_element_tuple_element_callable_abis = None
        if (
            tuple_element_dict_value_callable_abis is not None
            and not self._tuple_literal_supports_clean_dict_value_callable_abis(
                expr,
                tuple_type,
                tuple_element_dict_value_callable_abis,
            )
        ):
            tuple_element_dict_value_callable_abis = None

        tuple_storage_abi = (
            self._literal_callable_storage_abi(expr, tuple_type)
            if isinstance(tuple_type, HirTupleType) and not force_legacy_callable
            else None
        )
        tuple_metadata = self._merge_callable_storage_metadata(
            callable_storage_metadata_for_abi(tuple_storage_abi),
            {
                "tuple_elem_callable_abis": tuple_element_callable_abis,
                "tuple_elem_list_elem_callable_abis": (
                    tuple_element_list_element_callable_abis
                ),
                "tuple_elem_tuple_elem_callable_abis": (
                    tuple_element_tuple_element_callable_abis
                ),
                "tuple_elem_dict_value_callable_abis": (
                    tuple_element_dict_value_callable_abis
                ),
                "tuple_elem_ref_inner_callable_abis": (
                    tuple_element_ref_inner_callable_abis
                ),
            },
        )
        return tuple_storage_abi, tuple_metadata

    @override
    def _lower_tuple_literal_elements(
        self: ConstructorExpressionHost,
        expr: HirTupleLiteral,
        tuple_var: MirVar,
        tuple_storage_abi: CallableStorageAbi | None,
        tuple_metadata: CallableStorageMetadata,
    ) -> None:
        """Lower and write each literal element into a stable tuple field."""
        tuple_element_callable_abis = tuple_metadata.get("tuple_elem_callable_abis")
        tuple_element_list_element_callable_abis = tuple_metadata.get(
            "tuple_elem_list_elem_callable_abis"
        )
        tuple_element_tuple_element_callable_abis = tuple_metadata.get(
            "tuple_elem_tuple_elem_callable_abis"
        )
        tuple_element_dict_value_callable_abis = tuple_metadata.get(
            "tuple_elem_dict_value_callable_abis"
        )
        tuple_element_ref_inner_callable_abis = tuple_metadata.get(
            "tuple_elem_ref_inner_callable_abis"
        )

        element_types = (
            expr.resolved_type.elements
            if isinstance(expr.resolved_type, HirTupleType)
            else []
        )
        for index, element in enumerate(expr.elements):
            element_type = (
                element_types[index]
                if index < len(element_types)
                else element.resolved_type
            )
            element_storage_abi = self._tuple_child_callable_storage_abi(
                tuple_storage_abi,
                index,
            )
            element_var, _ = self._lower_expr_with_callable_abi_context(
                element,
                expected_type=element_type,
                allow_clean_callable=(
                    element_storage_abi is not None
                    and element_storage_abi.has_clean_callable()
                )
                or (
                    tuple_element_callable_abis is not None
                    and index < len(tuple_element_callable_abis)
                    and tuple_element_callable_abis[index] == "clean"
                )
                or (
                    tuple_element_list_element_callable_abis is not None
                    and index < len(tuple_element_list_element_callable_abis)
                    and tuple_element_list_element_callable_abis[index] == "clean"
                )
                or (
                    tuple_element_tuple_element_callable_abis is not None
                    and index < len(tuple_element_tuple_element_callable_abis)
                    and tuple_element_tuple_element_callable_abis[index] is not None
                )
                or (
                    tuple_element_dict_value_callable_abis is not None
                    and index < len(tuple_element_dict_value_callable_abis)
                    and tuple_element_dict_value_callable_abis[index] == "clean"
                )
                or (
                    tuple_element_ref_inner_callable_abis is not None
                    and index < len(tuple_element_ref_inner_callable_abis)
                    and tuple_element_ref_inner_callable_abis[index] == "clean"
                ),
            )
            element_address = self._current_func.new_var("tup_gep")
            element_address.type = element_type
            element_address.callable_storage_abi = element_storage_abi
            element_metadata = self._project_tuple_element_callable_metadata(
                tuple_var,
                index,
                tuple_storage_abi,
            )
            self._apply_projected_callable_storage_metadata(
                element_address,
                element_type,
                element_metadata,
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.GEP,
                    dest=element_address,
                    lhs=MirOperand(kind="var", value=tuple_var),
                    rhs=MirOperand(kind="const", value=index),
                )
            )
            self._current_block.instructions.append(
                MirInstr(
                    opcode=Opcode.STORE,
                    lhs=MirOperand(kind="var", value=element_var),
                    rhs=MirOperand(kind="var", value=element_address),
                )
            )
