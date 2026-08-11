"""Exception lowering 的 raise_construction 职责分片 3。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    BUILTIN_EXCEPTIONS,
    HirArrayType,
    HirCall,
    HirDictType,
    HirFuncType,
    HirFunction,
    HirListType,
    HirNameRef,
    HirRaise,
    HirSetType,
    HirTupleType,
    MirInstr,
    MirOperand,
    MirThrowTerminator,
    Opcode,
    contextmanager,
)
from cyc.mir.exception_contract import CleanCallableAnalysisContext

class _ExceptionLoweringRaiseConstruction03:
    """封装 raise_construction 相关的 zero-cost EH 行为。"""

    def _normalized_clean_callable_context(
        self,
        current_func: HirFunction | None,
        *,
        clean_callable_names: set[str] | None = None,
        clean_callable_list_names: set[str] | None = None,
        clean_callable_dict_names: set[str] | None = None,
        clean_callable_set_names: set[str] | None = None,
        clean_callable_tuple_names: set[str] | None = None,
        clean_callable_array_names: set[str] | None = None,
        clean_callable_list_iterator_names: set[str] | None = None,
        clean_callable_set_iterator_names: set[str] | None = None,
        clean_callable_tuple_iterator_names: set[str] | None = None,
        clean_callable_array_iterator_names: set[str] | None = None,
        clean_callable_dict_view_iterator_names: set[str] | None = None,
        legacy_callable_boundary_names: set[str] | None = None,
    ) -> CleanCallableAnalysisContext:
        base = self._clean_callable_context_for_function(current_func)
        context = {
            "clean_callable_names": set(
                base["clean_callable_names"] if clean_callable_names is None else clean_callable_names
            ),
            "clean_callable_list_names": set(
                base["clean_callable_list_names"]
                if clean_callable_list_names is None
                else clean_callable_list_names
            ),
            "clean_callable_dict_names": set(
                base["clean_callable_dict_names"]
                if clean_callable_dict_names is None
                else clean_callable_dict_names
            ),
            "clean_callable_set_names": set(
                base["clean_callable_set_names"] if clean_callable_set_names is None else clean_callable_set_names
            ),
            "clean_callable_tuple_names": set(
                base["clean_callable_tuple_names"]
                if clean_callable_tuple_names is None
                else clean_callable_tuple_names
            ),
            "clean_callable_array_names": set(
                base["clean_callable_array_names"]
                if clean_callable_array_names is None
                else clean_callable_array_names
            ),
            "clean_callable_list_iterator_names": set(
                base["clean_callable_list_iterator_names"]
                if clean_callable_list_iterator_names is None
                else clean_callable_list_iterator_names
            ),
            "clean_callable_set_iterator_names": set(
                base["clean_callable_set_iterator_names"]
                if clean_callable_set_iterator_names is None
                else clean_callable_set_iterator_names
            ),
            "clean_callable_tuple_iterator_names": set(
                base["clean_callable_tuple_iterator_names"]
                if clean_callable_tuple_iterator_names is None
                else clean_callable_tuple_iterator_names
            ),
            "clean_callable_array_iterator_names": set(
                base["clean_callable_array_iterator_names"]
                if clean_callable_array_iterator_names is None
                else clean_callable_array_iterator_names
            ),
            "clean_callable_dict_view_iterator_names": set(
                base["clean_callable_dict_view_iterator_names"]
                if clean_callable_dict_view_iterator_names is None
                else clean_callable_dict_view_iterator_names
            ),
        }
        context["legacy_callable_boundary_names"] = set(
            base["legacy_callable_boundary_names"]
            if legacy_callable_boundary_names is None
            else legacy_callable_boundary_names
        )
        return context

    def _clean_callable_context_from_var_map(self) -> dict[str, set[str]]:
        context = {
            "clean_callable_names": set(),
            "clean_callable_list_names": set(),
            "clean_callable_dict_names": set(),
            "clean_callable_set_names": set(),
            "clean_callable_tuple_names": set(),
            "clean_callable_array_names": set(),
            "clean_callable_list_iterator_names": set(),
            "clean_callable_set_iterator_names": set(),
            "clean_callable_tuple_iterator_names": set(),
            "clean_callable_array_iterator_names": set(),
            "clean_callable_dict_view_iterator_names": set(),
        }
        for name, var in getattr(self, "_var_map", {}).items():
            typ = self._canonical_type(getattr(var, "type", None))
            if isinstance(typ, HirFuncType) and getattr(var, "callable_abi", None) == "clean":
                context["clean_callable_names"].add(name)
            if isinstance(typ, HirListType) and (
                getattr(var, "list_elem_callable_abi", None) == "clean"
                or getattr(var, "list_elem_tuple_elem_callable_abis", None) is not None
            ):
                context["clean_callable_list_names"].add(name)
            if isinstance(typ, HirDictType) and (
                getattr(var, "dict_value_callable_abi", None) == "clean"
                or getattr(var, "dict_value_list_elem_callable_abi", None) == "clean"
                or getattr(var, "dict_value_tuple_elem_callable_abis", None) is not None
            ):
                context["clean_callable_dict_names"].add(name)
            if isinstance(typ, HirSetType) and getattr(var, "set_elem_callable_abi", None) == "clean":
                context["clean_callable_set_names"].add(name)
            if isinstance(typ, HirTupleType) and getattr(var, "tuple_elem_callable_abis", None) is not None:
                context["clean_callable_tuple_names"].add(name)
            if isinstance(typ, HirArrayType) and getattr(var, "callable_storage_abi", None) is not None:
                context["clean_callable_array_names"].add(name)
            if self._is_list_iterator_type(typ) and (
                getattr(var, "list_elem_callable_abi", None) == "clean"
                or getattr(var, "list_elem_tuple_elem_callable_abis", None) is not None
            ):
                context["clean_callable_list_iterator_names"].add(name)
            if self._is_set_iterator_type(typ) and getattr(var, "set_elem_callable_abi", None) == "clean":
                context["clean_callable_set_iterator_names"].add(name)
            if self._is_tuple_iterator_type(typ) and getattr(var, "tuple_elem_callable_abis", None) is not None:
                context["clean_callable_tuple_iterator_names"].add(name)
            if self._is_array_iterator_type(typ) and getattr(var, "callable_storage_abi", None) is not None:
                context["clean_callable_array_iterator_names"].add(name)
            if self._is_dict_view_iterator_type(typ) and (
                getattr(var, "dict_value_callable_abi", None) == "clean"
                or getattr(var, "dict_value_list_elem_callable_abi", None) == "clean"
                or getattr(var, "dict_value_tuple_elem_callable_abis", None) is not None
                or getattr(var, "tuple_elem_callable_abis", None) is not None
            ):
                context["clean_callable_dict_view_iterator_names"].add(name)
        return context

    @contextmanager
    def _without_zero_cost_catch_cleanup(self):
        saved = self._zero_cost_catch_cleanup_stack
        self._zero_cost_catch_cleanup_stack = []
        try:
            yield
        finally:
            self._zero_cost_catch_cleanup_stack = saved

    @contextmanager
    def _without_zero_cost_catch_body_consumption(self):
        saved = self._suppress_zero_cost_catch_body_consumption
        self._suppress_zero_cost_catch_body_consumption = True
        try:
            yield
        finally:
            self._suppress_zero_cost_catch_body_consumption = saved

    def _lower_zero_cost_catch_new_exception_raise(self, stmt: HirRaise) -> None:
        prelowered_user_exception_args = None
        prelowered_builtin_message = None
        if (
            self._zero_cost_builtin_raise_has_cleanup_safe_message(stmt)
            or self._zero_cost_catch_user_exception_raise_can_build_before_cleanup(stmt)
        ):
            thrown_object = self._build_zero_cost_raise_object(stmt)
        else:
            thrown_object = None
            if self._is_user_exception_raise(stmt):
                _, ctor, ctor_call = self._zero_cost_user_exception_raise_parts(stmt)
                prelowered_user_exception_args = self._lower_constructor_arg_exprs(ctor, ctor_call)
                if self._current_block.terminator is not None:
                    return
            elif self._is_builtin_exception_raise(stmt):
                prelowered_builtin_message = self._raise_message_value(stmt)
                if self._current_block.terminator is not None:
                    return
        self._emit_current_scope_cleanups_for_exception()
        current_class_name = (
            self._except_exception_payload_class_stack[-1]
            if self._except_exception_payload_class_stack
            else None
        )
        self._emit_zero_cost_catch_consumed_cleanup(
            current_class_name,
            self._zero_cost_catch_sequence_stack[-1],
        )
        if thrown_object is None:
            with self._without_zero_cost_catch_cleanup():
                thrown_object = self._build_zero_cost_raise_object(
                    stmt,
                    prelowered_user_exception_args=prelowered_user_exception_args,
                    prelowered_builtin_message=prelowered_builtin_message,
                )
        unwind_label = self._active_zero_cost_unwind_label()
        if unwind_label is not None:
            self._current_block.terminator = MirThrowTerminator(
                exception_object=thrown_object.object,
                unwind_label=unwind_label,
            )
            return
        self._current_block.terminator = MirInstr(
            opcode=Opcode.THROW,
            lhs=MirOperand(kind="var", value=thrown_object.object),
        )

    def _zero_cost_catch_user_exception_raise_can_build_before_cleanup(self, stmt: HirRaise) -> bool:
        expr = stmt.expr
        ctor = None
        arg_exprs = []
        if isinstance(expr, HirNameRef):
            if expr.name not in getattr(self, "_class_fields", {}) or expr.name in BUILTIN_EXCEPTIONS:
                return False
            ctor = expr.resolved_exception_constructor
            if ctor is not None and not isinstance(ctor, HirFunction):
                raise TypeError("resolved exception constructor must be a function")
        elif isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            if expr.callee.name not in getattr(self, "_class_fields", {}) or expr.callee.name in BUILTIN_EXCEPTIONS:
                return False
            if expr.runtime_kwarg_sources or expr.kw_unpack_args:
                return False
            ctor = getattr(expr, "resolved_ctor", None)
            arg_exprs.extend(expr.args)
            arg_exprs.extend((expr.kwargs or {}).values())
        else:
            return False
        if (
            isinstance(ctor, HirFunction)
            and self._function_exception_effect_summary(ctor, set()).may_unwind
        ):
            return False
        clean_context = self._clean_callable_context_from_var_map()
        for arg in arg_exprs:
            if self._expr_uses_dynamic_exception_abi_call(
                arg,
                **clean_context,
            ):
                return False
            if self._current_func is not None and self._expr_calls_explicit_exception_abi_function(
                arg,
                self._current_func,
                **clean_context,
            ):
                return False
        return True
