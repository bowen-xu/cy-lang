"""tuple literal 的 MIR lowering 与 callable metadata 传播。"""

from __future__ import annotations

from typing import override

from cyc.hir.nodes import HirTupleLiteral, HirTupleType, HirType
from cyc.hir.type_identity import semantic_types_equal
from cyc.mir.constructor_expression_host import ConstructorExpressionHost
from cyc.mir.expression_helper_contract import callable_storage_metadata_for_abi
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = ["ConstructorTupleLiteralMixin"]


class ConstructorTupleLiteralMixin(ConstructorExpressionHost):
    """降低 tuple literal 并按元素位置传播递归 callable metadata。"""

    @override
    def _lower_tuple_literal(
        self,
        expr: HirTupleLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """降低 tuple literal，并按元素位置传播递归 callable metadata。"""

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

        # 1. 从静态 tuple type 投影各层 callable ABI，再用 literal 实际形态收窄。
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

        # 2. tuple 本体是 address value；需要析构的元素由该临时值承担所有权。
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

        # 3. 每个元素在对应 ABI context 中 lowering，再写入稳定的 tuple field。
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
        return tuple_var, expr.resolved_type
