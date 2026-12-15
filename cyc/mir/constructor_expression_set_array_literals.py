"""MIR lowering for set literals and array constructors."""

from __future__ import annotations

from abc import ABC
from typing import TYPE_CHECKING, cast, override

from cyc.hir.nodes import HirArrayConsExpr, HirSetLiteral, HirSetType, HirType
from cyc.hir.type_identity import semantic_types_equal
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

__all__: list[str] = ["ConstructorSetArrayLiteralMixin"]


class ConstructorSetArrayLiteralMixin(_ConstructorExpressionHostBase, ABC):
    """Lower set literals and fixed-length array constructors."""

    @override
    def _lower_set_literal(
        self: ConstructorExpressionHost,
        expr: HirSetLiteral,
    ) -> tuple[MirVar, HirType | None]:
        """Lower a set literal and persist element callable ABI into container metadata."""

        set_type = self._canonical_type(expr.resolved_type)
        full_host = cast(FunctionLoweringHost, cast(object, self))
        std_set_cls = std_container_class_for_literal(
            full_host._classes, set_type, expr
        )
        if std_set_cls is not None:
            return lower_std_container_literal_expr(full_host, expr, std_set_cls)
        expected_stack = self._expected_clean_container_type_stack
        expected_type = (
            self._canonical_type(expected_stack[-1]) if expected_stack else None
        )
        if isinstance(expected_type, HirSetType) and semantic_types_equal(
            expected_type,
            set_type,
        ):
            set_type = expected_type
        if not isinstance(set_type, HirSetType):
            raise TypeError(f"Expected set type, got {set_type}")

        element_callable_abi = self._set_elem_callable_abi_for_clean_signature(set_type)
        set_storage_abi = (
            self._literal_callable_storage_abi(expr, set_type)
            if not self._force_legacy_callable_value_active()
            else None
        )
        element_storage_abi = self._set_element_callable_storage_abi(
            None,
            set_storage_abi,
        )
        values: list[MirVar] = []
        for element in expr.elements:
            element_var, _ = self._lower_expr_with_callable_abi_context(
                element,
                expected_type=set_type.inner,
                allow_clean_callable=(
                    element_callable_abi == "clean" or element_storage_abi is not None
                ),
            )
            values.append(element_var)

        set_var = self._current_func.new_var("set")
        set_var.type = expr.resolved_type
        set_var.callable_storage_abi = set_storage_abi
        set_metadata = self._project_set_element_callable_metadata(
            None, set_storage_abi
        )
        set_metadata = self._merge_callable_storage_metadata(
            set_metadata,
            {
                "elem_callable_abi": element_callable_abi,
                "elem_list_elem_callable_abi": None,
                "elem_tuple_elem_callable_abis": None,
                "elem_tuple_elem_list_elem_callable_abis": None,
                "elem_tuple_elem_tuple_elem_callable_abis": None,
                "elem_tuple_elem_dict_value_callable_abis": None,
                "elem_dict_value_callable_abi": None,
                "elem_dict_value_list_elem_callable_abi": None,
                "elem_dict_value_tuple_elem_callable_abis": None,
                "elem_dict_value_tuple_elem_list_elem_callable_abis": None,
                "elem_dict_value_tuple_elem_tuple_elem_callable_abis": None,
                "elem_dict_value_tuple_elem_dict_value_callable_abis": None,
            },
        )
        self._apply_projected_callable_storage_metadata(set_var, set_type, set_metadata)
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.SET_NEW,
                dest=set_var,
                rhs=MirOperand(
                    kind="const",
                    value={
                        "elem_type": set_type.inner,
                        "values": values,
                        **set_metadata,
                        "callable_storage_abi": set_storage_abi,
                    },
                ),
            )
        )
        set_var.mark_cleanup_resource_owned("set")
        return set_var, expr.resolved_type

    @override
    def _lower_array_constructor(
        self: ConstructorExpressionHost,
        expr: HirArrayConsExpr,
    ) -> tuple[MirVar, HirType | None]:
        """Construct a fixed-length array and propagate callable storage metadata for each element."""

        mir_function = self._current_func
        array_type = self._canonical_type(expr.resolved_type)
        array_storage_abi = self._callable_storage_abi_for_clean_signature(array_type)
        force_legacy_callable = self._force_legacy_callable_value_active()
        allow_clean_element = (
            not force_legacy_callable
            and self._type_can_use_clean_callable_storage_context(expr.element_type)
        )

        # 1. Establish the array address and overall ABI first; element addresses must be projected from that ABI rather than guessed individually.
        array_var = mir_function.new_var("array")
        array_var.type = expr.resolved_type
        array_var.callable_storage_abi = (
            None if force_legacy_callable else array_storage_abi
        )
        array_var.mark_as_address_value()
        self._current_block.instructions.append(
            MirInstr(opcode=Opcode.ALLOCA, dest=array_var)
        )

        # 2. Explicit elements follow expression lowering; default initialization generates zero values up to the static length.
        for index, element in enumerate(expr.elements):
            element_var, _ = self._lower_expr_with_callable_abi_context(
                element,
                expected_type=expr.element_type,
                allow_clean_callable=allow_clean_element,
            )
            self._emit_array_element_store(
                array_var,
                expr.element_type,
                index,
                element_var,
            )
        if expr.default_initialized:
            for index in range(self._array_size(expr.resolved_type)):
                element_var = self._zero_value(mir_function, expr.element_type)
                self._emit_array_element_store(
                    array_var,
                    expr.element_type,
                    index,
                    element_var,
                )
        return array_var, expr.resolved_type

    @override
    def _emit_array_element_store(
        self: ConstructorExpressionHost,
        array_var: MirVar,
        element_type: HirType,
        index: int,
        element_var: MirVar,
    ) -> None:
        """Write a value to an array element address while keeping address-side callable metadata consistent with the array."""

        element_address = self._current_func.new_var("arr_gep")
        element_address.type = element_type
        _ = self._apply_array_element_callable_storage_metadata(
            element_address,
            element_type,
            array_var,
        )
        self._current_block.instructions.append(
            MirInstr(
                opcode=Opcode.GEP,
                dest=element_address,
                lhs=MirOperand(kind="var", value=array_var),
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
