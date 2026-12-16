"""Unified recursive callable storage analysis for functions."""

from __future__ import annotations

from collections.abc import Mapping

__all__: list[str] = ["FunctionCallableContainerAnalysisMixin"]

from cyc.hir.nodes import (
    HirArrayConsExpr,
    HirArrayType,
    HirAttr,
    HirBinOp,
    HirCall,
    HirCrefExpr,
    HirCrefLoadExpr,
    HirCrefType,
    HirDictLiteral,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListLiteral,
    HirNameRef,
    HirParam,
    HirPtrType,
    HirRefExpr,
    HirRefType,
    HirSetLiteral,
    HirSlice,
    HirSubscript,
    HirTupleLiteral,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVariantConsExpr,
)
from cyc.hir.type_identity import semantic_types_equal, std_container_type_args
from cyc.hir.type_normalization import is_variant_family_type
from cyc.mir.callable_storage_abi import CallableStorageAbi
from cyc.mir.function_host import FunctionLoweringHost


def _merged_clean_names(*groups: set[str] | None) -> set[str]:
    merged: set[str] = set()
    for group in groups:
        if group:
            merged.update(group)
    return merged


class FunctionCallableContainerAnalysisMixin:
    """Evaluate recursive clean callable storage provenance across all type constructors."""

    def _expr_matches_clean_callable_storage(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        typ: HirType,
        expected: CallableStorageAbi | None,
        clean_locals: set[str] | None = None,
        clean_storage_names: Mapping[str, str] | set[str] | None = None,
    ) -> bool:
        canonical_type = self._canonical_type(typ)
        if canonical_type is None:
            return False
        typ = canonical_type
        if expected is None:
            return True
        if expected.kind == "callable":
            return self._expr_is_clean_callable_value(expr, clean_locals)
        if expr is None:
            return False
        if isinstance(expr, HirNameRef):
            if isinstance(clean_storage_names, Mapping):
                return clean_storage_names.get(expr.name) == expected.describe()
            if isinstance(clean_storage_names, set):
                return expr.name in clean_storage_names
            return False
        if isinstance(expr, HirAttr):
            attr_type = self._canonical_type(
                self._class_field_type_for_attr(expr) or expr.resolved_type
            )
            if not semantic_types_equal(attr_type, typ):
                return False
            field_abi = self._class_field_clean_callable_storage_abi(
                self._class_hint_for_expr(expr.obj),
                expr.name,
                attr_type,
            )
            if field_abi is not None and field_abi.describe() == expected.describe():
                return True
            obj_type = self._canonical_type(expr.obj.resolved_type)
            obj_abi = self._callable_storage_abi_for_clean_signature(obj_type)
            if (
                obj_type is not None
                and obj_abi is not None
                and (nested := obj_abi.field(expr.name)) is not None
                and nested.describe() == expected.describe()
            ):
                return self._expr_matches_clean_callable_storage(
                    expr.obj,
                    obj_type,
                    obj_abi,
                    clean_locals,
                    clean_storage_names,
                )
            return False
        if isinstance(expr, HirCrefLoadExpr):
            result_abi = self._callable_storage_abi_for_clean_signature(
                expr.resolved_type
            )
            return (
                result_abi is not None
                and result_abi.describe() == expected.describe()
                and self._expr_is_clean_ref_callable_storage_source(expr.source)
            )
        if isinstance(expr, HirCall):
            if self._expr_is_clean_ref_callable_storage_deref(expr, expected.kind):
                return True
            if self._call_returns_clean_callable_storage_matching(expr, expected):
                return True
            if expected.kind == "fields":
                ctor = self._resolved_constructor_for_call(expr)
                if isinstance(
                    ctor, HirFunction
                ) and self._function_supports_zero_cost_fast_path(ctor):
                    return self._constructor_call_args_match_clean_callable_storage(
                        expr, ctor, clean_locals, clean_storage_names
                    )
            return False
        if isinstance(expr, HirSubscript):
            return self._subscript_matches_clean_callable_storage(
                expr, typ, expected, clean_locals, clean_storage_names
            )
        if isinstance(expr, HirBinOp) and expr.op == "+":
            result_abi = self._callable_storage_abi_for_clean_signature(
                expr.resolved_type
            )
            if result_abi is None or result_abi.describe() != expected.describe():
                return False
            return self._expr_matches_clean_callable_storage(
                expr.left, typ, expected, clean_locals, clean_storage_names
            ) and self._expr_matches_clean_callable_storage(
                expr.right, typ, expected, clean_locals, clean_storage_names
            )
        if (
            expected.kind == "ref"
            and isinstance(typ, (HirRefType, HirCrefType))
            and isinstance(expr, (HirRefExpr, HirCrefExpr))
        ):
            child = self._ref_inner_callable_storage_abi(None, expected)
            return self._expr_matches_clean_callable_storage(
                expr.target, typ.inner, child, clean_locals, clean_storage_names
            )
        if (
            expected.kind == "tuple"
            and isinstance(typ, HirTupleType)
            and isinstance(expr, HirTupleLiteral)
        ):
            for index, child in enumerate(
                self._tuple_child_callable_storage_abis(expected)
            ):
                if child is None:
                    continue
                if index >= len(expr.elements):
                    return False
                if not self._expr_matches_clean_callable_storage(
                    expr.elements[index],
                    typ.elements[index],
                    child,
                    clean_locals,
                    clean_storage_names,
                ):
                    return False
            return True
        if (
            expected.kind == "array"
            and isinstance(typ, HirArrayType)
            and isinstance(expr, HirArrayConsExpr)
        ):
            child = self._array_element_callable_storage_abi(None, expected)
            return all(
                self._expr_matches_clean_callable_storage(
                    element,
                    typ.inner,
                    child,
                    clean_locals,
                    clean_storage_names,
                )
                for element in expr.elements
            )
        if (
            expected.kind == "variant"
            and is_variant_family_type(typ)
            and isinstance(expr, HirVariantConsExpr)
        ):
            index = expr.selected_index
            if index is None or index < 0 or index >= len(typ.members):
                return False
            if not self._callable_storage_has_child_coverage(
                expected, "variant", index + 1
            ):
                return False
            child = self._variant_member_callable_storage_abi(expected, index)
            if child is None:
                return True
            return self._expr_matches_clean_callable_storage(
                expr.value,
                typ.members[index],
                child,
                clean_locals,
                clean_storage_names,
            )
        if expected.kind == "fields" and isinstance(typ, HirUnresolvedType):
            return self._container_literal_matches_clean_callable_storage(
                expr, typ, expected, clean_locals, clean_storage_names
            )
        return False

    def _constructor_call_args_match_clean_callable_storage(
        self: FunctionLoweringHost,
        expr: HirCall,
        ctor: HirFunction,
        clean_locals: set[str] | None,
        clean_storage_names: Mapping[str, str] | set[str] | None,
    ) -> bool:
        params = [
            param
            for param in ctor.params
            if not param.is_args and not param.is_kwargs
        ]
        receiver_offset = 1 if params and params[0].name == "self" else 0
        for index, arg in enumerate(expr.args):
            param_index = index + receiver_offset
            if param_index >= len(params):
                continue
            param_type = self._canonical_type(
                params[param_index].type_annotation or params[param_index].resolved_type
            )
            if param_type is None:
                continue
            param_abi = self._callable_storage_abi_for_clean_signature(param_type)
            if param_abi is None:
                continue
            if not self._expr_matches_clean_callable_storage(
                arg, param_type, param_abi, clean_locals, clean_storage_names
            ):
                return False
        for name, arg in (expr.kwargs or {}).items():
            matched_param = next(
                (param for param in params if param.name == name), None
            )
            if matched_param is None:
                continue
            param_type = self._canonical_type(
                matched_param.type_annotation or matched_param.resolved_type
            )
            if param_type is None:
                continue
            param_abi = self._callable_storage_abi_for_clean_signature(param_type)
            if param_abi is None:
                continue
            if not self._expr_matches_clean_callable_storage(
                arg, param_type, param_abi, clean_locals, clean_storage_names
            ):
                return False
        return True

    def _container_literal_matches_clean_callable_storage(
        self: FunctionLoweringHost,
        expr: HirExpression,
        typ: HirUnresolvedType,
        expected: CallableStorageAbi,
        clean_locals: set[str] | None,
        clean_storage_names: Mapping[str, str] | set[str] | None,
    ) -> bool:
        if isinstance(expr, HirListLiteral):
            list_args = std_container_type_args(typ, self._classes, "list")
            if list_args is None or len(list_args) != 1:
                return False
            elem_type = list_args[0]
            elem_abi = self._callable_storage_abi_for_clean_signature(elem_type)
            if elem_abi is None:
                return False
            return all(
                self._expr_matches_clean_callable_storage(
                    element,
                    elem_type,
                    elem_abi,
                    clean_locals,
                    clean_storage_names,
                )
                for element in expr.elements
            )
        if isinstance(expr, HirSetLiteral):
            set_args = std_container_type_args(typ, self._classes, "set")
            if set_args is None or len(set_args) != 1:
                return False
            elem_type = set_args[0]
            elem_abi = self._callable_storage_abi_for_clean_signature(elem_type)
            if elem_abi is None:
                return False
            return all(
                self._expr_matches_clean_callable_storage(
                    element,
                    elem_type,
                    elem_abi,
                    clean_locals,
                    clean_storage_names,
                )
                for element in expr.elements
            )
        if isinstance(expr, HirDictLiteral):
            dict_args = std_container_type_args(typ, self._classes, "dict")
            if dict_args is None or len(dict_args) != 2:
                return False
            key_type, val_type = dict_args
            key_abi = self._callable_storage_abi_for_clean_signature(key_type)
            val_abi = self._callable_storage_abi_for_clean_signature(val_type)
            if key_abi is None and val_abi is None:
                return False
            for key_expr, val_expr in expr.entries:
                if key_abi is not None and not self._expr_matches_clean_callable_storage(
                    key_expr,
                    key_type,
                    key_abi,
                    clean_locals,
                    clean_storage_names,
                ):
                    return False
                if val_abi is not None and not self._expr_matches_clean_callable_storage(
                    val_expr,
                    val_type,
                    val_abi,
                    clean_locals,
                    clean_storage_names,
                ):
                    return False
            return expected.has_clean_callable()
        return False

    def _subscript_matches_clean_callable_storage(
        self: FunctionLoweringHost,
        expr: HirSubscript,
        result_type: HirType,
        expected: CallableStorageAbi,
        clean_locals: set[str] | None,
        clean_storage_names: Mapping[str, str] | set[str] | None,
    ) -> bool:
        obj_type = self._canonical_type(expr.obj.resolved_type)
        if obj_type is None:
            return False
        obj_abi = self._callable_storage_abi_for_clean_signature(obj_type)
        if obj_abi is None:
            return False
        is_slice = isinstance(expr.index, HirSlice) or expr.is_slice_value_subscript
        if is_slice:
            return (
                obj_abi.describe() == expected.describe()
                and self._expr_matches_clean_callable_storage(
                    expr.obj,
                    obj_type,
                    obj_abi,
                    clean_locals,
                    clean_storage_names,
                )
            )
        if isinstance(obj_type, HirPtrType):
            child = self._ref_inner_callable_storage_abi(None, obj_abi)
            return (
                child is not None
                and child.describe() == expected.describe()
                and self._expr_is_clean_ref_callable_storage_source(expr.obj)
            )
        if not self._expr_matches_clean_callable_storage(
            expr.obj,
            obj_type,
            obj_abi,
            clean_locals,
            clean_storage_names,
        ):
            return False
        if isinstance(obj_type, HirArrayType):
            child = self._array_element_callable_storage_abi(None, obj_abi)
            return child is not None and child.describe() == expected.describe()
        if isinstance(obj_type, HirTupleType):
            static_child = self._tuple_static_subscript_callable_storage_child_abi(
                expr, obj_abi
            )
            if static_child is not None:
                return static_child.describe() == expected.describe()
            return any(
                child is not None and child.describe() == expected.describe()
                for child in self._tuple_child_callable_storage_abis(obj_abi)
            )
        if isinstance(obj_type, HirUnresolvedType):
            result_abi = self._callable_storage_abi_for_clean_signature(result_type)
            if result_abi is None or result_abi.describe() != expected.describe():
                return False
            list_args = std_container_type_args(obj_type, self._classes, "list")
            if list_args is not None and len(list_args) == 1:
                elem_abi = self._callable_storage_abi_for_clean_signature(list_args[0])
                return elem_abi is not None and elem_abi.describe() == expected.describe()
            dict_args = std_container_type_args(obj_type, self._classes, "dict")
            if dict_args is not None and len(dict_args) == 2:
                val_abi = self._callable_storage_abi_for_clean_signature(dict_args[1])
                return val_abi is not None and val_abi.describe() == expected.describe()
            getitem_fn = expr.resolved_getitem_function
            if isinstance(getitem_fn, HirFunction):
                return (
                    self._function_returns_clean_callable_value(getitem_fn)
                    if expected.kind == "callable"
                    else self._function_returns_clean_callable_storage_value(getitem_fn)
                )
        return False

    def _expr_is_clean_callable_list_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool:
        if expr is None:
            return False
        list_type = self._canonical_type(expr.resolved_type)
        if not self._type_is_top_level_callable_list(list_type):
            return False
        assert list_type is not None
        expected = self._callable_storage_abi_for_clean_signature(list_type)
        return self._expr_matches_clean_callable_storage(
            expr,
            list_type,
            expected,
            clean_locals,
            _merged_clean_names(clean_list_names, clean_tuple_names, clean_dict_names),
        )

    def _expr_is_clean_callable_dict_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        clean_list_names: set[str] | None = None,
    ) -> bool:
        if expr is None:
            return False
        dict_type = self._canonical_type(expr.resolved_type)
        if not self._type_is_top_level_callable_dict_value(dict_type):
            return False
        assert dict_type is not None
        expected = self._callable_storage_abi_for_clean_signature(dict_type)
        return self._expr_matches_clean_callable_storage(
            expr,
            dict_type,
            expected,
            clean_locals,
            _merged_clean_names(clean_dict_names, clean_tuple_names, clean_list_names),
        )

    def _expr_is_clean_callable_set_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_set_names: set[str] | None = None,
    ) -> bool:
        if expr is None:
            return False
        set_type = self._canonical_type(expr.resolved_type)
        if not self._type_is_top_level_callable_set(set_type):
            return False
        assert set_type is not None
        expected = self._callable_storage_abi_for_clean_signature(set_type)
        return self._expr_matches_clean_callable_storage(
            expr,
            set_type,
            expected,
            clean_locals,
            clean_set_names,
        )

    def _expr_is_clean_callable_tuple_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_dict_names: set[str] | None = None,
    ) -> bool:
        if expr is None:
            return False
        tuple_type = self._canonical_type(expr.resolved_type)
        if not self._type_is_top_level_callable_tuple(tuple_type):
            return False
        assert tuple_type is not None
        expected = self._callable_storage_abi_for_clean_signature(tuple_type)
        return self._expr_matches_clean_callable_storage(
            expr,
            tuple_type,
            expected,
            clean_locals,
            _merged_clean_names(clean_tuple_names, clean_list_names, clean_dict_names),
        )

    def _expr_is_clean_callable_array_value(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_locals: set[str] | None = None,
        clean_array_names: set[str] | None = None,
    ) -> bool:
        if expr is None:
            return False
        array_type = self._canonical_type(expr.resolved_type)
        if not self._type_is_top_level_callable_array(array_type):
            return False
        assert array_type is not None
        expected = self._callable_storage_abi_for_clean_signature(array_type)
        return self._expr_matches_clean_callable_storage(
            expr,
            array_type,
            expected,
            clean_locals,
            clean_array_names,
        )

    def _expr_is_clean_callable_list_element(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_list_names: set[str] | None = None,
        *,
        clean_dict_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type(expr.resolved_type), HirFuncType):
            return False
        return self._expr_is_clean_callable_list_value(
            expr.obj,
            clean_list_names=clean_list_names,
            clean_dict_names=clean_dict_names,
            clean_tuple_names=clean_tuple_names,
        )

    def _expr_is_clean_callable_dict_element(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_dict_names: set[str] | None = None,
        *,
        clean_list_names: set[str] | None = None,
        clean_tuple_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type(expr.resolved_type), HirFuncType):
            return False
        return self._expr_is_clean_callable_dict_value(
            expr.obj,
            clean_dict_names=clean_dict_names,
            clean_tuple_names=clean_tuple_names,
            clean_list_names=clean_list_names,
        )

    def _expr_is_clean_callable_tuple_element(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_tuple_names: set[str] | None = None,
        *,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type(expr.resolved_type), HirFuncType):
            return False
        return self._expr_is_clean_callable_tuple_value(
            expr.obj,
            clean_locals=None,
            clean_tuple_names=clean_tuple_names,
            clean_list_names=clean_callable_list_names,
            clean_dict_names=clean_callable_dict_names,
        )

    def _expr_is_clean_callable_array_element(
        self: FunctionLoweringHost,
        expr: HirExpression | None,
        clean_array_names: set[str] | None = None,
    ) -> bool:
        if not isinstance(expr, HirSubscript):
            return False
        if not isinstance(self._canonical_type(expr.resolved_type), HirFuncType):
            return False
        return self._expr_is_clean_callable_array_value(
            expr.obj,
            clean_locals=None,
            clean_array_names=clean_array_names,
        )

    def _clean_callable_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        by_ref_ids = {id(captured) for captured in func.captured_by_ref}
        return {
            decl.name
            for decl in [
                *func.params,
                *(
                    captured
                    for captured in func.captured_vars
                    if id(captured) not in by_ref_ids
                ),
            ]
            if isinstance(decl.type_annotation or decl.resolved_type, HirFuncType)
            and not (
                isinstance(decl, HirParam)
                and self._callable_param_has_later_legacy_redefinition(decl, func)
            )
        }

    def _legacy_callable_boundary_param_names(
        self: FunctionLoweringHost, func: HirFunction | None
    ) -> set[str]:
        if not isinstance(func, HirFunction):
            return set()
        return {
            param.name
            for param in func.params
            if isinstance(param.type_annotation or param.resolved_type, HirFuncType)
            and self._callable_param_has_later_legacy_redefinition(param, func)
        }

    def _type_has_top_level_callable_storage_kind(
        self: FunctionLoweringHost, typ: HirType | None, kind: str
    ) -> bool:
        abi = self._callable_storage_abi_for_clean_signature(typ)
        return abi is not None and abi.kind == kind

    def _type_has_clean_callable_storage(
        self: FunctionLoweringHost, typ: HirType | None
    ) -> bool:
        abi = self._callable_storage_abi_for_clean_signature(typ)
        return abi is not None and abi.has_clean_callable()
