"""Shared MIR lowering helpers for expressions and lvalues."""

from __future__ import annotations

from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirCall,
    HirClass,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirFunction,
    HirListType,
    HirNameRef,
    HirRefType,
    HirSetType,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
)

from cyc.mir.callable_storage_abi import clean_callable_storage_abi_for_type, project_callable_storage_fields_for_abi

from cyc.mir.exception_abi import exception_record_field_index, is_exception_record_type

from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

_CALLABLE_STORAGE_METADATA_FIELDS = (
    "callable_storage_abi",
    "callable_abi",
    "legacy_callable_boundary",
    "list_elem_callable_abi",
    "list_elem_list_elem_callable_abi",
    "list_elem_tuple_elem_callable_abis",
    "list_elem_tuple_elem_tuple_elem_callable_abis",
    "list_elem_tuple_elem_list_elem_callable_abis",
    "list_elem_tuple_elem_dict_value_callable_abis",
    "list_elem_dict_value_callable_abi",
    "list_elem_dict_value_list_elem_callable_abi",
    "list_elem_dict_value_tuple_elem_callable_abis",
    "list_elem_dict_value_tuple_elem_list_elem_callable_abis",
    "list_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
    "list_elem_dict_value_tuple_elem_dict_value_callable_abis",
    "set_elem_callable_abi",
    "set_elem_list_elem_callable_abi",
    "set_elem_tuple_elem_callable_abis",
    "set_elem_tuple_elem_tuple_elem_callable_abis",
    "set_elem_tuple_elem_list_elem_callable_abis",
    "set_elem_tuple_elem_dict_value_callable_abis",
    "set_elem_dict_value_callable_abi",
    "set_elem_dict_value_list_elem_callable_abi",
    "set_elem_dict_value_tuple_elem_callable_abis",
    "set_elem_dict_value_tuple_elem_list_elem_callable_abis",
    "set_elem_dict_value_tuple_elem_tuple_elem_callable_abis",
    "set_elem_dict_value_tuple_elem_dict_value_callable_abis",
    "dict_value_callable_abi",
    "dict_value_list_elem_callable_abi",
    "dict_value_tuple_elem_callable_abis",
    "dict_value_tuple_elem_tuple_elem_callable_abis",
    "dict_value_tuple_elem_list_elem_callable_abis",
    "dict_value_tuple_elem_dict_value_callable_abis",
    "tuple_elem_callable_abis",
    "tuple_elem_tuple_elem_callable_abis",
    "tuple_elem_list_elem_callable_abis",
    "tuple_elem_dict_value_callable_abis",
    "tuple_elem_ref_inner_callable_abis",
    "ref_inner_callable_abi",
    "ref_inner_callable_storage_abi",
    "ref_inner_tuple_elem_callable_abis",
    "ref_inner_tuple_elem_list_elem_callable_abis",
    "ref_inner_tuple_elem_tuple_elem_callable_abis",
    "ref_inner_tuple_elem_dict_value_callable_abis",
)

from ._expression_helper_result_storage_01 import _ExpressionHelperResultStorage01
from ._expression_helper_child_projection_01 import _ExpressionHelperChildProjection01
from ._expression_helper_projected_metadata_01 import _ExpressionHelperProjectedMetadata01
from ._expression_helper_signature_metadata_01 import _ExpressionHelperSignatureMetadata01
from ._expression_helper_container_metadata_01 import _ExpressionHelperContainerMetadata01
from ._expression_helper_container_metadata_02 import _ExpressionHelperContainerMetadata02
from ._expression_helper_lowering_context_01 import _ExpressionHelperLoweringContext01
from ._expression_helper_scalar_and_operator_01 import _ExpressionHelperScalarAndOperator01

__all__: list[str] = ["ExpressionHelperMixin"]


class ExpressionHelperMixin(
    _ExpressionHelperResultStorage01,
    _ExpressionHelperChildProjection01,
    _ExpressionHelperProjectedMetadata01,
    _ExpressionHelperSignatureMetadata01,
    _ExpressionHelperContainerMetadata01,
    _ExpressionHelperContainerMetadata02,
    _ExpressionHelperLoweringContext01,
    _ExpressionHelperScalarAndOperator01,
):
    """组合 callable metadata、ABI context 与通用表达式 helper。"""
