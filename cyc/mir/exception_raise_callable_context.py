"""Maintain clean callables and catch temporary contexts required for raise lowering."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from cyc.exceptions import BUILTIN_EXCEPTIONS
from cyc.hir.nodes import (
    HirArrayType,
    HirCall,
    HirExpression,
    HirFunction,
    HirFuncType,
    HirNameRef,
    HirRaise,
    HirTupleType,
)
from cyc.hir.type_identity import std_container_type_args
from cyc.mir.eh import MirThrowTerminator
from cyc.mir.exception_contract import CleanCallableAnalysisContext
from cyc.mir.exception_lowering_host import ExceptionLoweringHost
from cyc.mir.expression_contract import mir_hir_type
from cyc.mir.ir import (
    MirInstr,
    MirOperand,
    Opcode,
)

__all__: list[str] = ["ExceptionRaiseCallableContextMixin"]


class ExceptionRaiseCallableContextMixin:
    """Provide callable context for raise construction and catch cleanup."""

    def _normalized_clean_callable_context(
        self: ExceptionLoweringHost,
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
        context: CleanCallableAnalysisContext = {
            "clean_callable_names": set(
                base["clean_callable_names"]
                if clean_callable_names is None
                else clean_callable_names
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
                base["clean_callable_set_names"]
                if clean_callable_set_names is None
                else clean_callable_set_names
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
            "legacy_callable_boundary_names": set(
                base["legacy_callable_boundary_names"]
                if legacy_callable_boundary_names is None
                else legacy_callable_boundary_names
            ),
        }
        return context

    def _clean_callable_context_from_var_map(
        self: ExceptionLoweringHost,
    ) -> CleanCallableAnalysisContext:
        context: CleanCallableAnalysisContext = {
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
            "legacy_callable_boundary_names": set(),
        }
        for name, var in self._var_map.items():
            typ = self._canonical_type(mir_hir_type(var))
            if isinstance(typ, HirFuncType) and var.callable_abi == "clean":
                context["clean_callable_names"].add(name)
            if var.callable_storage_abi is None:
                continue
            if std_container_type_args(typ, self._classes, "list") is not None:
                context["clean_callable_list_names"].add(name)
            if std_container_type_args(typ, self._classes, "dict") is not None:
                context["clean_callable_dict_names"].add(name)
            if std_container_type_args(typ, self._classes, "set") is not None:
                context["clean_callable_set_names"].add(name)
            if isinstance(typ, HirTupleType):
                context["clean_callable_tuple_names"].add(name)
            if isinstance(typ, HirArrayType):
                context["clean_callable_array_names"].add(name)
            if self._is_list_iterator_type(typ):
                context["clean_callable_list_iterator_names"].add(name)
            if self._is_set_iterator_type(typ):
                context["clean_callable_set_iterator_names"].add(name)
            if self._is_tuple_iterator_type(typ):
                context["clean_callable_tuple_iterator_names"].add(name)
            if self._is_array_iterator_type(typ):
                context["clean_callable_array_iterator_names"].add(name)
            if self._is_dict_view_iterator_type(typ):
                context["clean_callable_dict_view_iterator_names"].add(name)
        return context

    @contextmanager
    def _without_zero_cost_catch_cleanup(
        self: ExceptionLoweringHost,
    ) -> Generator[None]:
        saved_catch_stack = list(self._zero_cost_catch_cleanup_stack)
        saved_eh_regions = list(self._zero_cost_eh_region_stack)
        saved_suppressed = self._suppress_zero_cost_catch_body_consumption
        if saved_catch_stack:
            consumed_region = saved_catch_stack[-1].region
            remaining_catches = saved_catch_stack[:-1]
            _ = self.replace_zero_cost_catch_cleanup_stack(remaining_catches)
            self._zero_cost_eh_region_stack[:] = [
                region
                for region in saved_eh_regions
                if region is not consumed_region
            ]
            active_regions = self._active_zero_cost_eh_regions()
            suppress_outer = not (
                bool(active_regions)
                and bool(remaining_catches)
                and active_regions[-1] is remaining_catches[-1].region
            )
            self.set_catch_body_consumption_suppressed(suppress_outer)
        try:
            yield
        finally:
            self.set_catch_body_consumption_suppressed(saved_suppressed)
            self._zero_cost_eh_region_stack[:] = saved_eh_regions
            _ = self.replace_zero_cost_catch_cleanup_stack(saved_catch_stack)

    @contextmanager
    def _without_zero_cost_catch_body_consumption(
        self: ExceptionLoweringHost,
    ) -> Generator[None]:
        saved = self._suppress_zero_cost_catch_body_consumption
        self.set_catch_body_consumption_suppressed(True)
        try:
            yield
        finally:
            self.set_catch_body_consumption_suppressed(saved)

    def _lower_zero_cost_catch_new_exception_raise(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> None:
        prelowered_user_exception_args = None
        prelowered_builtin_message = None
        if self._zero_cost_builtin_raise_has_cleanup_safe_message(
            stmt
        ) or self._zero_cost_catch_user_exception_raise_can_build_before_cleanup(stmt):
            thrown_object = self._build_zero_cost_raise_object(stmt)
        else:
            thrown_object = None
            if self._is_user_exception_raise(stmt):
                _, ctor, ctor_call = self._zero_cost_user_exception_raise_parts(stmt)
                prelowered_user_exception_args = self._lower_constructor_arg_exprs(
                    ctor, ctor_call
                )
                if self._current_block.terminator is not None:
                    return
            elif self._is_builtin_exception_raise(stmt):
                prelowered_builtin_message = self._raise_message_value(stmt)
                if self._current_block.terminator is not None:
                    return
        current_class_name = (
            self._except_exception_payload_class_stack[-1]
            if self._except_exception_payload_class_stack
            else None
        )
        current_sequence = self._zero_cost_catch_sequence_stack[-1]
        with self._without_zero_cost_catch_cleanup():
            self._emit_current_scope_cleanups_for_exception()
            self._emit_zero_cost_catch_consumed_cleanup(
                current_class_name,
                current_sequence,
            )
            if thrown_object is None:
                thrown_object = self._build_zero_cost_raise_object(
                    stmt,
                    prelowered_user_exception_args=prelowered_user_exception_args,
                    prelowered_builtin_message=prelowered_builtin_message,
                )
            if thrown_object is None:
                raise RuntimeError(
                    "zero-cost raise did not construct an exception object"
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

    def _zero_cost_catch_user_exception_raise_can_build_before_cleanup(
        self: ExceptionLoweringHost, stmt: HirRaise
    ) -> bool:
        expr = stmt.expr
        ctor = None
        arg_exprs: list[HirExpression] = []
        if isinstance(expr, HirNameRef):
            if expr.name not in self._class_fields or expr.name in BUILTIN_EXCEPTIONS:
                return False
            ctor = expr.resolved_exception_constructor
            if ctor is not None and not isinstance(ctor, HirFunction):
                raise TypeError("resolved exception constructor must be a function")
        elif isinstance(expr, HirCall) and isinstance(expr.callee, HirNameRef):
            if (
                expr.callee.name not in self._class_fields
                or expr.callee.name in BUILTIN_EXCEPTIONS
            ):
                return False
            if expr.runtime_kwarg_sources or expr.kw_unpack_args:
                return False
            ctor = expr.resolved_ctor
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
            if (
                self._current_hir_func is not None
                and self._expr_calls_explicit_exception_abi_function(
                    arg,
                    self._current_hir_func,
                    **clean_context,
                )
            ):
                return False
        return True
