"""Lowering context and field location for expression helpers."""

from __future__ import annotations

from cyc.hir.class_layout import ordered_class_field_types
from cyc.hir.nodes import (
    HirAttr,
    HirCall,
    HirClass,
    HirCrefType,
    HirDictType,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirListType,
    HirNameRef,
    HirRefType,
    HirSetType,
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
)
from cyc.mir.exception_abi import exception_record_field_index, is_exception_record_type
from cyc.mir.expression_contract import ExpressionLoweringResult
from cyc.mir.expression_helper_host import ExpressionHelperHost
from cyc.mir.function_host import FunctionLoweringHost

__all__: list[str] = ["ExpressionValueContextMixin"]


class ExpressionValueContextMixin:
    """Encapsulate MIR helpers related to lowering_context."""

    def _expr_lowers_to_clean_callable(
        self: ExpressionHelperHost, expr: HirExpression | None
    ) -> bool:
        if expr is None:
            return False
        if isinstance(expr, HirNameRef):
            alloc = self._var_map.get(expr.name)
            if alloc is not None and alloc.callable_abi == "clean":
                return True
            target = (
                expr.resolved_def
                if isinstance(expr.resolved_def, HirFunction)
                else expr.function_value_target
            )
            if isinstance(
                target, HirFunction
            ) and self._callable_target_can_use_clean_abi(target):
                return True
        return self._expr_is_clean_callable_value(expr)

    def _lower_expr_with_callable_abi_context(
        self: ExpressionHelperHost,
        expr: HirExpression,
        *,
        expected_type: HirType | None = None,
        allow_clean_callable: bool = True,
    ) -> ExpressionLoweringResult:
        expected_type = self._canonical_type(expected_type)
        force_legacy = (
            not allow_clean_callable
            and self._type_contains_runtime_callable_storage(expected_type)
        )
        needs_clean_context = (
            allow_clean_callable
            and self._type_can_use_clean_callable_storage_context(expected_type)
        )
        if not force_legacy and not needs_clean_context:
            return self._lower_expr(expr)
        expected_depth = len(self._expected_clean_callable_type_stack)
        legacy_depth = len(self._force_legacy_callable_value_stack)
        if allow_clean_callable and isinstance(expected_type, HirFuncType):
            self._expected_clean_callable_type_stack.append(expected_type)
        container_depth = len(self._expected_clean_container_type_stack)
        if allow_clean_callable and isinstance(
            expected_type, (HirListType, HirDictType, HirTupleType, HirSetType)
        ):
            self._expected_clean_container_type_stack.append(expected_type)
        tuple_depth = len(self._expected_tuple_elem_callable_abis_stack)
        if allow_clean_callable and isinstance(expected_type, HirTupleType):
            expected_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(
                expected_type
            )
            if expected_tuple_abis is not None:
                self._expected_tuple_elem_callable_abis_stack.append(
                    expected_tuple_abis
                )
        if force_legacy:
            self._force_legacy_callable_value_stack.append(True)
        try:
            return self._lower_expr(expr)
        finally:
            del self._expected_clean_callable_type_stack[expected_depth:]
            del self._expected_clean_container_type_stack[container_depth:]
            del self._force_legacy_callable_value_stack[legacy_depth:]
            del self._expected_tuple_elem_callable_abis_stack[tuple_depth:]

    def _force_legacy_callable_value_active(self: ExpressionHelperHost) -> bool:
        return bool(self._force_legacy_callable_value_stack)

    def _expected_clean_callable_value_type(
        self: ExpressionHelperHost,
    ) -> HirFuncType | None:
        stack = self._expected_clean_callable_type_stack
        if not stack:
            return None
        expected = self._canonical_type(stack[-1])
        return expected if isinstance(expected, HirFuncType) else None

    def _get_field_idx(self: ExpressionHelperHost, attr: HirAttr) -> int:
        """Resolve field name to index from class definition."""
        field_name = attr.name
        slice_idx = self._slice_field_idx(attr.obj, field_name)
        if slice_idx is not None:
            return slice_idx
        exception_record_idx = self._exception_record_field_idx(attr.obj, field_name)
        if exception_record_idx is not None:
            return exception_record_idx
        cls_name = self._class_hint_for_expr(attr.obj)
        if cls_name:
            fields = self._class_fields.get(cls_name, {})
            if field_name in fields:
                return fields[field_name]
            raise AttributeError(f"Class {cls_name} has no field {field_name}")

        matches = [
            (name, fields[field_name])
            for name, fields in self._class_fields.items()
            if field_name in fields
        ]
        if len(matches) == 1:
            return matches[0][1]
        if len(matches) > 1:
            classes = ", ".join(name for name, _ in matches)
            raise AttributeError(f"Ambiguous field {field_name}; found in {classes}")
        raise AttributeError(f"Unknown field {field_name}")

    def _class_field_type_for_attr(
        self: FunctionLoweringHost,
        attr: HirAttr,
    ) -> HirType | None:
        field_name = attr.name
        if self._slice_field_idx(attr.obj, field_name) is not None:
            return None
        if self._exception_record_field_idx(attr.obj, field_name) is not None:
            return None
        cls_name = self._class_hint_for_expr(attr.obj)
        if cls_name:
            cls = self._classes.get(cls_name)
            if cls is None:
                return None
            field_type = ordered_class_field_types(cls, self._classes).get(field_name)
            return field_type if isinstance(field_type, HirType) else None

        matches: list[tuple[str, HirType]] = []
        for name, cls in self._classes.items():
            field_type = ordered_class_field_types(cls, self._classes).get(field_name)
            if isinstance(field_type, HirType):
                matches.append((name, field_type))
        if len(matches) == 1:
            return matches[0][1]
        return None

    def _slice_field_idx(
        self: ExpressionHelperHost, obj: HirExpression, field_name: str
    ) -> int | None:
        obj_type = self._canonical_type(obj.resolved_type)
        if not isinstance(obj_type, HirUnresolvedType) or obj_type.name != "slice":
            return None
        indexes = {
            "start": 0,
            "stop": 1,
            "step": 2,
            "has_start": 3,
            "has_stop": 4,
            "has_step": 5,
        }
        if field_name not in indexes:
            raise AttributeError(f"slice has no field {field_name}")
        return indexes[field_name]

    def _exception_record_field_idx(
        self: ExpressionHelperHost, obj: HirExpression, field_name: str
    ) -> int | None:
        obj_type = self._canonical_type(obj.resolved_type)
        if not is_exception_record_type(obj_type):
            return None
        return exception_record_field_index(field_name)

    def _class_hint_for_expr(
        self: FunctionLoweringHost,
        expr: HirExpression,
    ) -> str | None:
        """Best-effort class name for a HIR expression in the current lowering scope."""
        if isinstance(expr.resolved_type, HirVrefType):
            inner = expr.resolved_type.inner
            if isinstance(inner, HirUnresolvedType):
                return inner.name
        if isinstance(expr.resolved_type, (HirRefType, HirCrefType)):
            inner = expr.resolved_type.inner
            if (
                isinstance(inner, HirUnresolvedType)
                and inner.name in self._class_fields
            ):
                return inner.name
        expr_type = expr.resolved_type
        if (
            isinstance(expr_type, HirUnresolvedType)
            and expr_type.name in self._class_fields
        ):
            return expr_type.name
        if isinstance(expr, HirNameRef):
            var = self._var_map.get(expr.name)
            if var is not None and var.type_hint:
                return var.type_hint
            for param in self._current_func.params:
                if param.name == f"%{expr.name}" and param.type_hint:
                    return param.type_hint
            if expr.resolved_type and isinstance(expr.resolved_type, HirUnresolvedType):
                return (
                    expr.resolved_type.name
                    if expr.resolved_type.name in self._class_fields
                    else None
                )
        if isinstance(expr, HirAttr):
            expr_type = expr.resolved_type
            if (
                isinstance(expr_type, HirUnresolvedType)
                and expr_type.name in self._class_fields
            ):
                return expr_type.name
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            target = expr.callee.resolved_def
            if isinstance(target, HirClass):
                return target.name
        return None

    def _complete_call_args(
        self: ExpressionHelperHost,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]:
        """Fill keyword/default arguments for a statically resolved call."""
        kwargs = kwargs or {}
        completed = list(args)
        param_offset = (
            1 if skip_self and func.params and func.params[0].name == "self" else 0
        )
        params = func.params[param_offset:]
        captured_count = len(func.captured_vars)
        callable_param_count = len(params) - captured_count

        for param in params[len(completed) : callable_param_count]:
            if param.name in kwargs:
                completed.append(kwargs[param.name])
            elif param.default is not None:
                completed.append(param.default)
            elif kwargs:
                # Let the existing verifier/type inference own the diagnostic for
                # missing required arguments. Lowering keeps the original arity.
                break

        return completed
