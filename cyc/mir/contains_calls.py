"""MIR lowering for built-in ``.contains(...)`` method calls."""

from __future__ import annotations

from cyc.hir.nodes import HirArrayType, HirCall, HirDictType, HirListType, HirSetType, HirTupleType
from cyc.mir.ir import MirInstr, MirOperand, Opcode


class ContainsCallLoweringMixin:
    """Lower container ``contains`` methods by delegating to membership lowering."""

    def _lower_builtin_contains_method_call(self, expr: HirCall):
        if not expr.args or not hasattr(expr.callee, "obj"):
            return None

        obj = expr.callee.obj
        method_name = expr.callee.name
        if method_name != "contains":
            return None

        collection_type = self._canonical_type(obj.resolved_type)
        needle_expr = expr.args[0]
        if isinstance(collection_type, HirListType):
            return self._lower_list_membership(obj, needle_expr, collection_type), expr.resolved_type
        if isinstance(collection_type, HirArrayType):
            return self._lower_array_membership(obj, needle_expr, collection_type), expr.resolved_type
        if isinstance(collection_type, HirTupleType):
            return self._lower_tuple_membership(obj, needle_expr, collection_type), expr.resolved_type
        if isinstance(collection_type, (HirDictType, HirSetType)):
            return self._lower_hash_container_contains(obj, needle_expr, collection_type, expr.resolved_type), expr.resolved_type

        return None

    def _lower_hash_container_contains(self, obj, needle_expr, collection_type: HirDictType | HirSetType, result_type):
        obj_var, _ = self._lower_expr(obj)
        result = self._current_func.new_var("contains")
        result.type = result_type

        if isinstance(collection_type, HirDictType):
            needle_var, _ = self._lower_expr(needle_expr)
            opcode = Opcode.DICT_CONTAINS
            meta = {"key_type": collection_type.key, "key": needle_var}
        else:
            needle_var, _ = self._lower_expr_with_callable_abi_context(
                needle_expr,
                expected_type=collection_type.inner,
                allow_clean_callable=self._type_can_use_clean_callable_storage_context(collection_type.inner),
            )
            opcode = Opcode.SET_CONTAINS
            set_callable_storage_abi = getattr(obj_var, "callable_storage_abi", None)
            meta = {
                "elem_type": collection_type.inner,
                "value": needle_var,
                **self._project_set_element_callable_metadata(obj_var, set_callable_storage_abi),
                "callable_storage_abi": set_callable_storage_abi,
            }

        self._current_block.instructions.append(MirInstr(
            opcode=opcode,
            dest=result,
            lhs=MirOperand(kind="var", value=obj_var),
            rhs=MirOperand(kind="const", value=meta),
        ))
        return result
