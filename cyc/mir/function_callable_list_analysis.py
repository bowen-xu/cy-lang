"""函数列表 callable storage 分析。"""

from __future__ import annotations

__all__: list[str] = ["FunctionCallableListAnalysisMixin"]

from cyc.hir.nodes import (
    HirAttr,
    HirBinOp,
    HirCall,
    HirDictType,
    HirExpression,
    HirFuncType,
    HirListLiteral,
    HirListType,
    HirNameRef,
    HirSlice,
    HirSubscript,
    HirTupleType,
    HirType,
)
from cyc.mir.function_host import FunctionLoweringHost


class FunctionCallableListAnalysisMixin:
    """封装 callable_storage_analysis 相关的 MIR lowering 行为。"""

    def _expr_is_clean_callable_list_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool:
        if isinstance(expr, HirNameRef):
            return expr.name in (clean_list_names or set())
        if isinstance(expr, HirAttr):
            field_type = self._class_field_type_for_attr(expr) or (expr).resolved_type
            class_hint = self._class_hint_for_expr(expr.obj)
            return (
                self._class_field_clean_callable_storage_abi_kind(
                    class_hint,
                    expr.name,
                    field_type,
                    "list",
                )
                or self._class_field_clean_callable_list_elem_abi(
                    class_hint,
                    expr.name,
                    field_type,
                )
                is not None
                or self._class_field_clean_callable_list_tuple_abis(
                    class_hint,
                    expr.name,
                    field_type,
                )
                is not None
                or self._class_field_clean_callable_list_list_elem_abi(
                    class_hint,
                    expr.name,
                    field_type,
                )
                is not None
            )
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, "list"):
                return True
            if self._call_has_runtime_kwargs_unpack(expr):
                return False
            list_type = self._canonical_type((expr).resolved_type)
            expected = self._callable_storage_abi_for_clean_signature(list_type)
            if (
                expected is not None
                and (expected).kind == "list"
                and self._call_returns_clean_callable_storage_matching(expr, expected)
            ):
                return True
            targets = self._call_target_functions(expr)
            return bool(targets) and all(
                self._function_returns_clean_callable_list_value(resolved)
                for resolved in targets
            )
        # 第一步：容器访问沿来源 storage 递归证明，区分切片与元素读取。
        if isinstance(expr, HirSubscript):
            return self._expr_is_clean_callable_list_subscript(
                expr,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )

        # 第二步：拼接同时证明左右值；literal 按元素 storage 形态逐层证明。
        if isinstance(expr, HirBinOp) and expr.op == "+":
            return self._expr_is_clean_callable_list_concat(
                expr,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if not isinstance(expr, HirListLiteral):
            return False
        return self._expr_is_clean_callable_list_literal(
            expr,
            clean_locals,
            clean_list_names,
            clean_tuple_names,
            clean_dict_names,
        )

    def _clean_callable_list_subscript_source_result(
        self: FunctionLoweringHost,
        expr: HirSubscript,
        result_type: HirType | None,
        obj_type: HirType | None,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool | None:
        """解析 list subscript 的容器来源投影，未命中时返回 ``None``。"""

        if (
            isinstance(result_type, HirListType)
            and isinstance(obj_type, HirListType)
            and self._list_elem_list_elem_callable_abi_for_clean_signature(obj_type)
            == "clean"
            and self._type_is_top_level_callable_list(result_type)
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if (
            isinstance(result_type, HirListType)
            and isinstance(obj_type, HirListType)
            and self._list_elem_tuple_callable_abis_for_clean_signature(obj_type)
            is not None
            and (
                self._list_elem_tuple_callable_abis_for_clean_signature(result_type)
                is not None
                or self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                    result_type
                )
                is not None
                or self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                    result_type
                )
                is not None
            )
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if (
            isinstance(result_type, HirListType)
            and isinstance(obj_type, HirTupleType)
            and isinstance(self._canonical_type(result_type.inner), HirFuncType)
            and self._tuple_type_list_elem_callable_abis_for_clean_signature(obj_type)
            is not None
        ):
            return self._expr_is_clean_callable_tuple_value(
                expr.obj,
                clean_locals,
                clean_tuple_names,
                clean_list_names=clean_list_names,
                clean_dict_names=clean_dict_names,
            )
        if (
            isinstance(result_type, HirListType)
            and isinstance(obj_type, HirDictType)
            and self._dict_value_list_elem_callable_abi_for_clean_signature(obj_type)
            == "clean"
            and self._type_is_top_level_callable_list(result_type)
        ):
            return self._expr_is_clean_callable_dict_value(
                expr.obj,
                clean_locals,
                clean_dict_names=clean_dict_names,
                clean_tuple_names=clean_tuple_names,
            )
        if (
            isinstance(result_type, HirListType)
            and isinstance(obj_type, HirDictType)
            and self._dict_value_tuple_callable_abis_for_clean_signature(obj_type)
            is not None
            and self._list_elem_tuple_callable_abis_for_clean_signature(result_type)
            is not None
        ):
            return self._expr_is_clean_callable_dict_value(
                expr.obj,
                clean_locals,
                clean_dict_names=clean_dict_names,
                clean_tuple_names=clean_tuple_names,
            )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirListType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and self._list_elem_dict_value_callable_abi_for_clean_signature(obj_type)
            is not None
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirListType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and self._list_elem_dict_tuple_callable_abis_for_clean_signature(obj_type)
            is not None
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        if (
            isinstance(result_type, HirDictType)
            and isinstance(obj_type, HirListType)
            and self._type_is_top_level_callable_dict_value(result_type)
            and (
                self._list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(
                    obj_type
                )
                is not None
                or self._list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(
                    obj_type
                )
                is not None
                or self._list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(
                    obj_type
                )
                is not None
            )
        ):
            return self._expr_is_clean_callable_list_value(
                expr.obj,
                clean_locals,
                clean_list_names,
                clean_tuple_names,
                clean_dict_names,
            )
        return None

    def _expr_is_clean_callable_list_subscript(
        self: FunctionLoweringHost,
        expr: HirSubscript,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """证明 list subscript 结果继承来源值的 clean callable storage。"""

        result_type = self._canonical_type((expr).resolved_type)
        obj_type = self._canonical_type((expr.obj).resolved_type)
        source_result = self._clean_callable_list_subscript_source_result(
            expr,
            result_type,
            obj_type,
            clean_locals,
            clean_list_names,
            clean_tuple_names,
            clean_dict_names,
        )
        if source_result is not None:
            return source_result
        if not isinstance(obj_type, HirListType) or (
            not isinstance(self._canonical_type(obj_type.inner), HirFuncType)
            and self._list_elem_list_elem_callable_abi_for_clean_signature(obj_type)
            is None
            and self._list_elem_tuple_callable_abis_for_clean_signature(obj_type)
            is None
            and self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                obj_type
            )
            is None
            and self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                obj_type
            )
            is None
            and self._list_elem_dict_value_callable_abi_for_clean_signature(obj_type)
            is None
            and self._list_elem_dict_tuple_callable_abis_for_clean_signature(obj_type)
            is None
            and self._list_elem_dict_tuple_list_elem_callable_abis_for_clean_signature(
                obj_type
            )
            is None
            and self._list_elem_dict_tuple_tuple_elem_callable_abis_for_clean_signature(
                obj_type
            )
            is None
            and self._list_elem_dict_tuple_dict_value_callable_abis_for_clean_signature(
                obj_type
            )
            is None
        ):
            return False
        is_slice = isinstance(expr.index, HirSlice) or expr.is_slice_value_subscript
        return (
            is_slice
            and isinstance(expr.obj, HirNameRef)
            and expr.obj.name in (clean_list_names or set())
        )

    def _expr_is_clean_callable_list_concat(
        self: FunctionLoweringHost,
        expr: HirBinOp,
        clean_locals: set[str] | None,
        clean_list_names: set[str] | None,
        clean_tuple_names: set[str] | None,
        clean_dict_names: set[str] | None,
    ) -> bool:
        """证明 list 拼接的两侧都满足同一 clean callable storage 约束。"""

        result_type = self._canonical_type((expr).resolved_type)
        if not isinstance(result_type, HirListType) or (
            not isinstance(self._canonical_type(result_type.inner), HirFuncType)
            and self._list_elem_list_elem_callable_abi_for_clean_signature(result_type)
            is None
            and self._list_elem_tuple_callable_abis_for_clean_signature(result_type)
            is None
            and self._list_elem_tuple_tuple_elem_callable_abis_for_clean_signature(
                result_type
            )
            is None
            and self._list_elem_tuple_dict_value_callable_abis_for_clean_signature(
                result_type
            )
            is None
        ):
            return False
        return self._expr_is_clean_callable_list_value(
            expr.left,
            clean_locals,
            clean_list_names,
            clean_tuple_names,
            clean_dict_names,
        ) and self._expr_is_clean_callable_list_value(
            expr.right,
            clean_locals,
            clean_list_names,
            clean_tuple_names,
            clean_dict_names,
        )
