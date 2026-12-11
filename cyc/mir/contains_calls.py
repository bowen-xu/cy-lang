"""MIR lowering for built-in ``.contains(...)`` method calls."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from cyc.hir.nodes import (
    HirArrayType,
    HirAttr,
    HirCall,
    HirDictType,
    HirExpression,
    HirListType,
    HirSetType,
    HirTupleType,
    HirType,
)
from cyc.mir.eh import MirHashQueryInvokeTerminator
from cyc.mir.function_host import FunctionLoweringHost
from cyc.mir.ir import MirInstr, MirOperand, MirVar, Opcode

__all__: list[str] = [
    "ContainsCallLoweringHost",
    "ContainsCallLoweringMixin",
    "lower_builtin_contains_method_call",
    "lower_hash_container_contains",
]


if TYPE_CHECKING:

    class ContainsCallLoweringHost(FunctionLoweringHost, Protocol):
        """Declare membership collaboration capabilities consumed by contains lowering."""

        def _lower_list_membership(
            self, _obj: HirExpression, _needle: HirExpression, _collection_type: HirListType
        ) -> MirVar: ...

        def _lower_array_membership(
            self, _obj: HirExpression, _needle: HirExpression, _collection_type: HirArrayType
        ) -> MirVar: ...

        def _lower_tuple_membership(
            self, _obj: HirExpression, _needle: HirExpression, _collection_type: HirTupleType
        ) -> MirVar: ...

        def _project_set_element_callable_metadata(
            self,
            _set_var: MirVar | None,
            _set_callable_storage_abi: object = None,
        ) -> dict[str, object]: ...

        def _active_zero_cost_call_unwind_label(self) -> str | None: ...
        def _zero_cost_function_cleanup_unwind_label(self) -> str | None: ...

else:

    class ContainsCallLoweringHost(FunctionLoweringHost):
        """Runtime-empty host marker for contains lowering."""


def lower_builtin_contains_method_call(
    host: ContainsCallLoweringHost,
    expr: HirCall,
) -> tuple[MirVar, HirType] | None:
    """Lower container ``contains`` methods by delegating to membership lowering."""

    if not expr.args or not isinstance(expr.callee, HirAttr):
        return None
    obj = expr.callee.obj
    if expr.callee.name != "contains":
        return None
    collection_type = host._canonical_type(obj.resolved_type)
    result_type = expr.resolved_type
    if result_type is None:
        raise TypeError("contains call requires a resolved result type")
    needle_expr = expr.args[0]
    if isinstance(collection_type, HirListType):
        return host._lower_list_membership(  # pyright: ignore[reportPrivateUsage] cross-responsibility
            obj, needle_expr, collection_type
        ), result_type
    if isinstance(collection_type, HirArrayType):
        return host._lower_array_membership(  # pyright: ignore[reportPrivateUsage] cross-responsibility
            obj, needle_expr, collection_type
        ), result_type
    if isinstance(collection_type, HirTupleType):
        return host._lower_tuple_membership(  # pyright: ignore[reportPrivateUsage] cross-responsibility
            obj, needle_expr, collection_type
        ), result_type
    if isinstance(collection_type, (HirDictType, HirSetType)):
        return (
            lower_hash_container_contains(host, obj, needle_expr, collection_type, result_type),
            result_type,
        )
    return None


def lower_hash_container_contains(
    host: ContainsCallLoweringHost,
    obj: HirExpression,
    needle_expr: HirExpression,
    collection_type: HirDictType | HirSetType,
    result_type: HirType,
) -> MirVar:
    """Lower dict/set membership while preserving callable-storage metadata."""

    obj_var, _ = host._lower_expr(obj)
    result = host._current_func.new_var("contains")
    result.type = result_type
    if isinstance(collection_type, HirDictType):
        needle_var, _ = host._lower_expr(needle_expr)
        opcode = Opcode.DICT_CONTAINS
        meta = {"key_type": collection_type.key, "key": needle_var}
    else:
        needle_var, _ = host._lower_expr_with_callable_abi_context(
            needle_expr,
            expected_type=collection_type.inner,
            allow_clean_callable=host._type_can_use_clean_callable_storage_context(
                collection_type.inner
            ),
        )
        opcode = Opcode.SET_CONTAINS
        set_callable_storage_abi = obj_var.callable_storage_abi
        projected_metadata = (
            host._project_set_element_callable_metadata(  # pyright: ignore[reportPrivateUsage] cross-responsibility
                obj_var, set_callable_storage_abi
            )
        )
        meta = {
            "elem_type": collection_type.inner,
            "value": needle_var,
            **projected_metadata,
            "callable_storage_abi": set_callable_storage_abi,
        }
    instruction = MirInstr(
        opcode=opcode,
        dest=result,
        lhs=MirOperand(kind="var", value=obj_var),
        rhs=MirOperand(kind="const", value=meta),
    )
    unwind = host._active_zero_cost_call_unwind_label()  # pyright: ignore[reportPrivateUsage]  # cross-responsibility host
    if unwind is None:
        unwind = host._zero_cost_function_cleanup_unwind_label()  # pyright: ignore[reportPrivateUsage]  # cross-responsibility host
    if unwind is not None:
        normal = host._current_func.new_block("hash_query_normal")
        host._current_block.terminator = MirHashQueryInvokeTerminator(
            instruction=instruction,
            normal_label=normal.label,
            unwind_label=unwind,
        )
        host._set_current_block(normal)
    else:
        host._current_block.instructions.append(instruction)
    return result


class ContainsCallLoweringMixin:
    """Compatibility mixin delegating to explicit contains lowering functions."""

    def _lower_builtin_contains_method_call(
        self: ContainsCallLoweringHost,
        expr: HirCall,
    ) -> tuple[MirVar, HirType] | None:
        return lower_builtin_contains_method_call(self, expr)

    def _lower_hash_container_contains(
        self: ContainsCallLoweringHost,
        obj: HirExpression,
        needle_expr: HirExpression,
        collection_type: HirDictType | HirSetType,
        result_type: HirType,
    ) -> MirVar:
        return lower_hash_container_contains(
            self, obj, needle_expr, collection_type, result_type
        )
