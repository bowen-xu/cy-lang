"""Expression helper 的 lowering_context 职责分片 1。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.expr_utils import (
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
    HirTupleType,
    HirType,
    HirUnresolvedType,
    HirVrefType,
    exception_record_field_index,
    is_exception_record_type,
)

class _ExpressionHelperLoweringContext01:
    """封装 lowering_context 相关的 MIR helper。"""

    def _expr_lowers_to_clean_callable(self, expr: HirExpression | None) -> bool:
        if expr is None:
            return False
        if isinstance(expr, HirNameRef):
            alloc = getattr(self, "_var_map", {}).get(expr.name)
            if getattr(alloc, "callable_abi", None) == "clean":
                return True
            target = (
                expr.resolved_def
                if isinstance(expr.resolved_def, HirFunction)
                else expr.function_value_target
            )
            if self._callable_target_can_use_clean_abi(target):
                return True
        if hasattr(self, "_expr_is_clean_callable_value"):
            return bool(self._expr_is_clean_callable_value(expr))
        return False

    def _lower_expr_with_callable_abi_context(
        self,
        expr: HirExpression,
        *,
        expected_type: HirType | None = None,
        allow_clean_callable: bool = True,
    ):
        expected_type = self._canonical_type(expected_type)
        force_legacy = (
            not allow_clean_callable
            and self._type_contains_runtime_callable_storage(expected_type)
        )
        needs_clean_context = allow_clean_callable and self._type_can_use_clean_callable_storage_context(expected_type)
        if not force_legacy and not needs_clean_context:
            return self._lower_expr(expr)
        expected_stack = getattr(self, "_expected_clean_callable_type_stack", [])
        legacy_stack = getattr(self, "_force_legacy_callable_value_stack", [])
        if allow_clean_callable and isinstance(expected_type, HirFuncType):
            self._expected_clean_callable_type_stack = [*expected_stack, expected_type]
        container_stack = getattr(self, "_expected_clean_container_type_stack", [])
        if allow_clean_callable and isinstance(expected_type, (HirListType, HirDictType, HirTupleType, HirSetType)):
            self._expected_clean_container_type_stack = [*container_stack, expected_type]
        tuple_stack = getattr(self, "_expected_tuple_elem_callable_abis_stack", [])
        if allow_clean_callable and isinstance(expected_type, HirTupleType):
            expected_tuple_abis = self._tuple_type_callable_abis_for_clean_signature(expected_type)
            if expected_tuple_abis is not None:
                self._expected_tuple_elem_callable_abis_stack = [*tuple_stack, expected_tuple_abis]
        if force_legacy:
            self._force_legacy_callable_value_stack = [*legacy_stack, True]
        try:
            return self._lower_expr(expr)
        finally:
            self._expected_clean_callable_type_stack = expected_stack
            self._expected_clean_container_type_stack = container_stack
            self._force_legacy_callable_value_stack = legacy_stack
            self._expected_tuple_elem_callable_abis_stack = tuple_stack

    def _force_legacy_callable_value_active(self) -> bool:
        return bool(getattr(self, "_force_legacy_callable_value_stack", []))

    def _expected_clean_callable_value_type(self) -> HirFuncType | None:
        stack = getattr(self, "_expected_clean_callable_type_stack", [])
        if not stack:
            return None
        expected = self._canonical_type(stack[-1])
        return expected if isinstance(expected, HirFuncType) else None

    def _get_field_idx(self, attr: HirAttr) -> int:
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

        matches = [(name, fields[field_name]) for name, fields in self._class_fields.items() if field_name in fields]
        if len(matches) == 1:
            return matches[0][1]
        if len(matches) > 1:
            classes = ', '.join(name for name, _ in matches)
            raise AttributeError(f"Ambiguous field {field_name}; found in {classes}")
        raise AttributeError(f"Unknown field {field_name}")

    def _class_field_type_for_attr(self, attr: HirAttr):
        field_name = attr.name
        if self._slice_field_idx(attr.obj, field_name) is not None:
            return None
        if self._exception_record_field_idx(attr.obj, field_name) is not None:
            return None
        cls_name = self._class_hint_for_expr(attr.obj)
        if cls_name:
            cls = self._classes.get(cls_name)
            fields = getattr(cls, "_field_types", {}) if cls is not None else {}
            return fields.get(field_name)

        matches = []
        for name, cls in self._classes.items():
            fields = getattr(cls, "_field_types", {}) or {}
            if field_name in fields:
                matches.append((name, fields[field_name]))
        if len(matches) == 1:
            return matches[0][1]
        return None

    def _slice_field_idx(self, obj: HirExpression, field_name: str) -> int | None:
        obj_type = self._canonical_type(getattr(obj, "resolved_type", None))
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

    def _exception_record_field_idx(self, obj: HirExpression, field_name: str) -> int | None:
        obj_type = self._canonical_type(getattr(obj, "resolved_type", None))
        if not is_exception_record_type(obj_type):
            return None
        return exception_record_field_index(field_name)

    def _class_hint_for_expr(self, expr: HirExpression) -> str | None:
        """Best-effort class name for a HIR expression in the current lowering scope."""
        if isinstance(getattr(expr, "resolved_type", None), HirVrefType):
            inner = expr.resolved_type.inner
            if isinstance(inner, HirUnresolvedType):
                return inner.name
        if isinstance(getattr(expr, "resolved_type", None), (HirRefType, HirCrefType)):
            inner = expr.resolved_type.inner
            if isinstance(inner, HirUnresolvedType) and inner.name in self._class_fields:
                return inner.name
        expr_type = getattr(expr, "resolved_type", None)
        if isinstance(expr_type, HirUnresolvedType) and expr_type.name in self._class_fields:
            return expr_type.name
        if isinstance(expr, HirNameRef):
            var = self._var_map.get(expr.name)
            if var and getattr(var, 'type_hint', None):
                return var.type_hint
            for param in getattr(self._current_func, "params", []):
                if param.name == f"%{expr.name}" and getattr(param, "type_hint", None):
                    return param.type_hint
            if expr.resolved_type and isinstance(expr.resolved_type, HirUnresolvedType):
                return expr.resolved_type.name if expr.resolved_type.name in self._class_fields else None
        if isinstance(expr, HirAttr):
            expr_type = getattr(expr, "resolved_type", None)
            if isinstance(expr_type, HirUnresolvedType) and expr_type.name in self._class_fields:
                return expr_type.name
        if isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            target = expr.callee.resolved_def
            if isinstance(target, HirClass):
                return target.name
        return None

    def _complete_call_args(
        self,
        func: HirFunction,
        args: list[HirExpression],
        kwargs: dict[str, HirExpression] | None = None,
        *,
        skip_self: bool = False,
    ) -> list[HirExpression]:
        """Fill keyword/default arguments for a statically resolved call."""
        kwargs = kwargs or {}
        completed = list(args)
        param_offset = 1 if skip_self and func.params and func.params[0].name == 'self' else 0
        params = func.params[param_offset:]
        captured_count = len(func.captured_vars if hasattr(func, 'captured_vars') else [])
        callable_param_count = len(params) - captured_count

        for param in params[len(completed):callable_param_count]:
            if param.name in kwargs:
                completed.append(kwargs[param.name])
            elif param.default is not None:
                completed.append(param.default)
            elif kwargs:
                # Let the existing verifier/type inference own the diagnostic for
                # missing required arguments. Lowering keeps the original arity.
                break

        return completed
