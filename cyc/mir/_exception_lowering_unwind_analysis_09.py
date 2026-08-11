"""Exception lowering 的 unwind_analysis 职责分片 9。"""

from __future__ import annotations

__all__: list[str] = []

from cyc.mir.exceptions import (
    HirAttr,
    HirCall,
    HirClass,
    HirFunction,
)
from cyc.mir.variant_contract import resolved_type_object_constructor_cases


class _ExceptionLoweringUnwindAnalysis09:
    """封装 unwind_analysis 相关的 zero-cost EH 行为。"""

    def _stmt_call_unwind_exception_names(
        self,
        stmt,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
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
    ) -> set[str] | None:
        names: set[str] = set()
        metadata_names = self._metadata_stmt_unwind_exception_names(
            stmt,
            visiting,
            current_func=current_func,
        )
        if metadata_names is None:
            return None
        names.update(metadata_names)
        for expr in self._stmt_expressions(stmt):
            for node in self._walk_expressions(expr):
                metadata_expr_names = self._metadata_expr_unwind_exception_names(
                    node,
                    visiting,
                    current_func=current_func,
                )
                if metadata_expr_names is None:
                    return None
                names.update(metadata_expr_names)
                if not isinstance(node, HirCall):
                    continue
                if self._call_is_known_no_unwind_builtin_name(node):
                    continue
                if self._call_is_known_no_unwind_runtime_method(node):
                    continue
                if self._call_is_known_no_unwind_ref_deref(node):
                    continue
                if self._call_is_known_no_unwind_clean_callable_iter(
                    node,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                ):
                    continue
                if self._vref_dynamic_call_can_use_clean_abi(node):
                    vref_names = self._vref_call_unwind_exception_names(
                        node,
                        visiting,
                    )
                    if vref_names is None:
                        callee = node.callee
                        receiver = (
                            self._effective_vref_receiver_expr(callee.obj)
                            if isinstance(callee, HirAttr)
                            else None
                        )
                        if not (
                            receiver is not None
                            and self._vref_receiver_is_type_object_owned_result_view(
                                receiver
                            )
                        ):
                            return None
                    else:
                        names.update(vref_names)
                        continue
                thrown_names = self._call_unwind_exception_names_in_zero_cost_context(
                    node,
                    visiting,
                    current_func=current_func,
                    clean_callable_names=clean_callable_names,
                    clean_callable_list_names=clean_callable_list_names,
                    clean_callable_dict_names=clean_callable_dict_names,
                    clean_callable_set_names=clean_callable_set_names,
                    clean_callable_tuple_names=clean_callable_tuple_names,
                    clean_callable_array_names=clean_callable_array_names,
                    clean_callable_list_iterator_names=clean_callable_list_iterator_names,
                    clean_callable_set_iterator_names=clean_callable_set_iterator_names,
                    clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
                    clean_callable_array_iterator_names=clean_callable_array_iterator_names,
                    clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
                    legacy_callable_boundary_names=legacy_callable_boundary_names,
                )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
        return names

    def _metadata_stmt_unwind_exception_names(
        self,
        stmt,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None:
        return self._metadata_targets_unwind_exception_names(
            self._metadata_stmt_target_functions(stmt),
            visiting,
            current_func=current_func,
        )

    def _metadata_expr_unwind_exception_names(
        self,
        expr,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None:
        return self._metadata_targets_unwind_exception_names(
            self._metadata_expr_target_functions(expr),
            visiting,
            current_func=current_func,
        )

    def _metadata_targets_unwind_exception_names(
        self,
        targets: list[HirFunction],
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
    ) -> set[str] | None:
        names: set[str] = set()
        for target in targets:
            thrown_names = (
                self._call_target_unwind_exception_names_in_zero_cost_context(
                    target,
                    visiting,
                    call=None,
                    current_func=current_func,
                )
            )
            if thrown_names is None:
                return None
            names.update(thrown_names)
        return names

    def _call_unwind_exception_names_in_zero_cost_context(
        self,
        call: HirCall,
        visiting: set[int],
        *,
        current_func: HirFunction | None = None,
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
    ) -> set[str] | None:
        type_object_ctor_names = (
            self._type_object_constructor_call_unwind_exception_names(
                call,
                visiting,
                current_func=current_func,
            )
        )
        if type_object_ctor_names is not None:
            return type_object_ctor_names
        class_ctor_names = self._class_value_constructor_call_unwind_exception_names(
            call,
            visiting,
            current_func=current_func,
        )
        if class_ctor_names is not None:
            return class_ctor_names
        targets = self._call_target_functions(call)
        if targets:
            names: set[str] = set()
            for target in targets:
                thrown_names = (
                    self._call_target_unwind_exception_names_in_zero_cost_context(
                        target,
                        visiting,
                        call=call,
                        current_func=current_func,
                    )
                )
                if thrown_names is None:
                    return None
                names.update(thrown_names)
            return names
        return self._clean_callable_call_unwind_exception_names(
            call,
            current_func=current_func,
            visiting=visiting,
            clean_callable_names=clean_callable_names,
            clean_callable_list_names=clean_callable_list_names,
            clean_callable_dict_names=clean_callable_dict_names,
            clean_callable_set_names=clean_callable_set_names,
            clean_callable_tuple_names=clean_callable_tuple_names,
            clean_callable_array_names=clean_callable_array_names,
            clean_callable_list_iterator_names=clean_callable_list_iterator_names,
            clean_callable_set_iterator_names=clean_callable_set_iterator_names,
            clean_callable_tuple_iterator_names=clean_callable_tuple_iterator_names,
            clean_callable_array_iterator_names=clean_callable_array_iterator_names,
            clean_callable_dict_view_iterator_names=clean_callable_dict_view_iterator_names,
            legacy_callable_boundary_names=legacy_callable_boundary_names,
        )

    def _class_value_constructor_call_unwind_exception_names(
        self,
        call: HirCall,
        visiting: set[int],
        *,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        if not hasattr(self, "_constructor_class_for_call"):
            return None
        cls = self._constructor_class_for_call(call)
        if not isinstance(cls, HirClass):
            return None
        ctor = self._resolved_constructor_for_call(call)
        if isinstance(ctor, HirFunction):
            return self._call_target_body_unwind_exception_names_in_zero_cost_context(
                ctor,
                visiting,
                call=call,
                current_func=current_func,
            )
        if (
            getattr(call, "args", None)
            or getattr(call, "kwargs", None)
            or getattr(call, "kw_unpack_args", None)
        ):
            return None
        return set()

    def _type_object_constructor_call_unwind_exception_names(
        self,
        call: HirCall,
        visiting: set[int],
        *,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        cases = resolved_type_object_constructor_cases(
            call.runtime_dispatch.interface_type_object_constructor_cases
        )
        if not cases:
            return None
        names: set[str] = set()
        table_args = self._interface_type_object_constructor_table_args(call, cases)
        if table_args is None:
            return None
        arg_exprs, _ = table_args
        for arg in arg_exprs:
            arg_names = self._expr_call_unwind_exception_names(
                arg,
                visiting,
                current_func=current_func,
            )
            if arg_names is None:
                return None
            names.update(arg_names)
        for case in cases:
            ctor = case.constructor
            if ctor is None:
                continue
            if not self._function_supports_zero_cost_fast_path(ctor):
                return None
            ctor_names = (
                self._call_target_body_unwind_exception_names_in_zero_cost_context(
                    ctor,
                    visiting,
                    call=call,
                    current_func=current_func,
                )
            )
            if ctor_names is None:
                return None
            names.update(ctor_names)
        return names

    def _call_target_unwind_exception_names_in_zero_cost_context(
        self,
        target: HirFunction,
        visiting: set[int],
        *,
        call: HirCall | None,
        current_func: HirFunction | None,
    ) -> set[str] | None:
        if self._function_is_unsupported_exception_abi_boundary(target):
            if (
                call is None
                or current_func is None
                or self._call_target_uses_unbridgeable_explicit_exception_abi(
                    call,
                    target,
                )
            ):
                return None
        return self._call_target_body_unwind_exception_names_in_zero_cost_context(
            target,
            visiting,
            call=call,
            current_func=current_func,
        )
